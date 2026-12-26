"""v0.4.0 provider isolation, tools, HTTPS dashboard and rollback bridge."""
import json
import os
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import requests
from pi84 import protocol as p, preferences, providers, groq, tools_panel as t, remote_update, calc_ota
from pi84.config import Config
from pi84.history import History
from pi84.dashboard import Dashboard
from pi84.network import Network
from test_ota_v031 import PTY
import ota
import rollback
import manual_ota

class ProviderTests(unittest.TestCase):
    def test_profiles_migrate_isolate_secrets_and_change_endpoint(self):
        with tempfile.TemporaryDirectory() as d:
            cfg=Config(Path(d)/"config")
            cfg.update(api_key="gsk_original",model=preferences.QWEN)
            providers.save(cfg,"openai","test-model","sk_test",vision=True)
            self.assertEqual(providers.profile(cfg).provider,"openai")
            self.assertTrue(providers.profile(cfg).vision)
            self.assertEqual(preferences.encode(cfg)[0],2)
            self.assertEqual(cfg.get("api_key"),"gsk_original")
            self.assertNotIn("sk_test",repr(providers.profile(cfg)))
            providers.save(cfg,"compatible","vision/test","abc","https://example.org/v1",True)
            providers.save(cfg,"compatible","next-model","","https://other.example/v1")
            self.assertEqual(providers.profile(cfg).key,"")
            self.assertEqual(providers.profile(cfg,"openai").key,"sk_test")
            providers.choose(cfg,"groq")
            self.assertEqual(providers.profile(cfg).model,preferences.QWEN)
            self.assertEqual(preferences.encode(cfg)[0],1)
            self.assertEqual(Config(cfg.path).get("api_key"),"gsk_original")

    def test_quota_headers_and_retention(self):
        values=groq.quota_headers({"X-RateLimit-Remaining-Requests":"91","x-ratelimit-limit-requests":"100",
                                   "x-ratelimit-remaining-tokens":"6500","x-ratelimit-limit-tokens":"8000"})
        self.assertEqual(values,[91,100,6500,8000])
        self.assertIsNone(groq.quota_headers({"x-ratelimit-remaining-requests":"bad"}))
        with tempfile.TemporaryDirectory() as d:
            h=History(Path(d)/"h");h.record_quota("model",values)
            self.assertEqual(h.quota("model")[:4],tuple(values))
            self.assertEqual(h.quota("different"),(None,None,None,None,None))

    def test_endpoint_policy(self):
        for u in ["http://example.org/v1","http://8.8.8.8/v1","https://user:pass@example.org/v1",
                  "https://example.org/v1?key=abc","file:///etc/passwd","https://foo\\bar/v1"]:
            with self.assertRaises(ValueError,msg=u):providers.endpoint(u)
        self.assertEqual(providers.endpoint("http://192.168.1.15:11434/v1/"),"http://192.168.1.15:11434/v1")
        with tempfile.TemporaryDirectory() as d:
            cfg=Config(Path(d)/"cfg")
            with self.assertRaises(ValueError):providers.save(cfg,"compatible","test","secret","http://127.0.0.1/v1")

    def test_generic_sse_request_image_and_usage(self):
        class R:
            ok=True
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def iter_lines(self,**_):
                yield b'data: {"choices":[{"delta":{"content":"Example"}}]}'
                yield b'data: {"choices":[],"usage":{"prompt_tokens":20,"completion_tokens":4}}'
                yield b'data: [DONE]'
        profile=providers.Profile("compatible","https://example.org/v1","test","fake",True)
        settings={**preferences.DEFAULT,"instructions":"Use short sentences."}
        usage={}
        with patch("pi84.groq.requests.post",return_value=R()) as mock:
            answer="".join(providers.stream(profile,[],"what",b"jpeg",threading.Event(),settings,usage))
        self.assertEqual(answer,"Example");self.assertEqual(usage,dict(input=20,output=4,exact=True))
        args,kwargs=mock.call_args
        self.assertEqual(args[0],"https://example.org/v1/chat/completions")
        self.assertEqual(kwargs["headers"],{"Authorization":"Bearer fake"})
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["json"]["max_tokens"],1024)
        self.assertIn("Use short sentences",kwargs["json"]["messages"][0]["content"])
        self.assertIn("image_url",kwargs["json"]["messages"][-1]["content"][1])
        self.assertNotIn("reasoning_effort",kwargs["json"])
        with self.assertRaises(groq.APIError):
            providers.stream(providers.Profile("openai","https://api.openai.com/v1","text","fake",False),
                             [],"x",b"image",threading.Event(),settings,{})

class HistoryTests(unittest.TestCase):
    def test_search_photo_favorites_and_title_preservation(self):
        with tempfile.TemporaryDirectory() as d:
            h=History(Path(d)/"history")
            a=h.new();h.append(a,"Please explain algebra","linear equation",b"photo")
            self.assertEqual(h.title(a),"Photo: explain algebra")
            b=h.new();h.rename(b,"My saved chat");h.append(b,"test","100% complete")
            self.assertEqual(h.title(b),"My saved chat")
            self.assertEqual(h.search("LINEAR")[0][0][0],a)
            self.assertEqual(h.search("%")[0][0][0],b)
            self.assertEqual(h.search("' OR 1=1 --"),([],False))
            pics,_=h.photos();self.assertEqual(pics[0][0],a)
            self.assertEqual(h.photo(a,pics[0][1]),b"photo")
            f=h.save_favorite("","Explain carefully.")
            self.assertEqual(h.favorite(f)[1],"Explain carefully.")
            h.save_favorite("Study","Explain steps.",f)
            self.assertEqual(History(h.path).favorite(f),("Study","Explain steps."))
            h.delete_favorite(f)
            self.assertEqual(h.favorites(),([],False))
            c=h.new();h.append(c,"No title","reply",auto_titles=False)
            self.assertEqual(h.title(c),"New conversation")

    def test_smart_context_bounded_and_edit_excludes_future(self):
        with tempfile.TemporaryDirectory() as d:
            h=History(Path(d)/"h");chat=h.new()
            for i in range(16):h.append(chat,"prompt "+str(i)+" a"*100,"answer "+str(i)+" b"*100)
            result=h.smart_context(chat,budget=2500)
            self.assertLessEqual(sum(len(r["content"]) for r in result),2500)
            self.assertIn("Earlier chat excerpts",result[0]["content"])
            self.assertIn("answer 15",result[-1]["content"])
            rows,_=h.messages(chat,0);cut=rows[-3][0]
            context=h.smart_context(chat,cut,budget=2500)
            self.assertNotIn("answer 15"," ".join(x["content"] for x in context))
            self.assertEqual(h.messages(chat,0)[0][-1][2][:9],"answer 15")

class WifiTests(unittest.TestCase):
    def test_setup_can_join_without_groq_key(self):
        from pi84.portal import validate
        with tempfile.TemporaryDirectory() as d:
            cfg=Config(Path(d)/"cfg")
            values=validate({"ssid":["MyWiFi"],"password":["password1"],"key":[""],"model":[preferences.GPT]},cfg)
            self.assertTrue(values["keep_provider"])
            self.assertEqual(values["key"],"")

    def test_scan_and_validated_saved_selection(self):
        with tempfile.TemporaryDirectory() as d:
            net=Network(Config(Path(d)/"cfg"))
            result=SimpleNamespace(stdout="*:My\\:WiFi:70:WPA2\n:Other:55:WPA2\n:My\\:WiFi:20:WPA2\n")
            with patch("pi84.network.nm",return_value=result):
                self.assertEqual(net.wifi_info(True)[0],(True,"My:WiFi",70,"WPA2"))
            uuid="11111111-1111-4111-8111-111111111111"
            result.stdout=f"{uuid}:802-11-wireless:Saved\\:Network\ninvalid:wifi:Reject\n"
            with patch("pi84.network.nm",return_value=result):
                self.assertEqual(net.saved_wifi(),[(uuid,"Saved:Network")])
                with self.assertRaises(ValueError):net.request_saved("arbitrary")
                net.request_saved(uuid);self.assertEqual(net.saved_requests.get_nowait(),uuid)
                (net.cfg.path.parent/"ota-pending.json").touch()
                with self.assertRaises(ValueError):net.request_saved(uuid)

class NativeToolsTests(unittest.TestCase):
    def test_real_wire_search_favorites_gallery_and_switch(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link:
            self.assertEqual(link.receive(p.FEATURES,0).payload,b"\x7f")
            self.assertEqual(link.receive(p.PROVIDER_STATE,0).payload[0],0)
            link.send(p.CHAT_CURRENT,1);link.receive(p.DONE,1)
            s=link.session;chat=s.chat;s.store.append(chat,"locate needle","answer",b"jpeg")
            def panel(rid,kind,query=b""):
                link.send(p.TOOL_LIST,rid,struct.pack("<BH",kind,0)+query)
                return link.receive(p.TOOL_BEGIN,rid)
            self.assertEqual(panel(2,t.SEARCH,b"needle").payload,bytes([t.SEARCH,0,0,0]))
            self.assertEqual(struct.unpack_from("<I",link.receive(p.TOOL_ROW,2).payload)[0],chat);link.receive(p.DONE,2)
            link.send(p.TOOL_ACTION,3,bytes([t.FAVORITE_SAVE])+b"Explain photosynthesis");link.receive(p.DONE,3)
            panel(4,t.FAVORITES)
            fid=struct.unpack_from("<I",link.receive(p.TOOL_ROW,4).payload)[0];link.receive(p.DONE,4)
            link.send(p.TOOL_ACTION,5,bytes([t.FAVORITE_GET])+struct.pack("<I",fid))
            self.assertEqual(link.receive(p.TOOL_TEXT,5).payload,b"Explain photosynthesis");link.receive(p.DONE,5)
            panel(6,t.GALLERY);row=link.receive(p.TOOL_ROW,6).payload;link.receive(p.DONE,6)
            with patch("pi84.camera.preview",return_value=bytes([16])*19200):
                link.send(p.TOOL_ACTION,7,bytes([t.PHOTO])+row[:8])
                link.receive(p.PREVIEW_BEGIN,7);link.receive(p.PREVIEW_END,7)
            link.send(p.TOOL_ACTION,8,bytes([t.INSTRUCTIONS_SAVE])+b"Use concise explanations.")
            link.receive(p.DONE,8);self.assertEqual(s.cfg.get("instructions"),"Use concise explanations.")
            link.send(p.TOOL_ACTION,9,bytes([t.PROVIDER_SELECT,2]))
            self.assertEqual(link.receive(p.PREF_STATE,9).payload[0],1)
            self.assertEqual(link.receive(p.PROVIDER_STATE,9).payload[0],1);link.receive(p.DONE,9)
            link.send(p.TOOL_LIST,10,b"\xff\0\0");link.receive(p.ERROR,10)

    def test_rollback_waits_for_physical_restart_ack(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link,patch("pi84.remote_update.check",return_value=("ready",("dir","token"))) as check,patch("pi84.remote_update.apply") as apply:
            link.send(p.ROLLBACK,17)
            self.assertEqual(link.receive(p.UPDATE_NONE,17).payload,b"RESTART")
            apply.assert_not_called()
            link.ack(calc_ota.ACK_RESTART,rid=17)
            for _ in range(30):
                if apply.called:break
                time.sleep(.02)
            apply.assert_called_once_with(("dir","token"))
            self.assertEqual(check.call_args.kwargs["action"],"rollback")

class DashboardTests(unittest.TestCase):
    def test_https_auth_csrf_escaping_and_settings(self):
        class Net:
            def settings_changed(self):pass
            def status(self):return "READY\nTest"
            def wifi_info(self,_):return [(True,"<script>",80,"WPA2")]
            def saved_wifi(self):return []
        with tempfile.TemporaryDirectory() as d:
            cfg=Config(Path(d)/"config")
            cfg.update(api_key="gsk_secret_never_echo")
            dash=Dashboard(cfg,Net(),"127.0.0.1",0)
            s=requests.Session();s.trust_env=False;s.verify=str(Path(dash.temp.name)/"cert.pem")
            try:
                self.assertTrue(dash.origin.startswith("https://"))
                self.assertEqual(len(dash.fingerprint),64)
                chat=dash.store.new();dash.store.append(chat,"<script>test</script>","reply",b"sample")
                addr=dash.origin
                response=s.get(addr+"/chats",timeout=5)
                self.assertIn("Sign in",response.text)
                self.assertNotIn("&lt;script&gt;",response.text)
                data=dict(action="login",csrf=dash.login_token,password=dash.password)
                self.assertRegex(dash.password,r"^[0-9]{6}$")
                self.assertEqual(s.post(addr+"/action",data={**data,"csrf":"bad"},timeout=5).status_code,403)
                self.assertEqual(dash.failures,0)
                self.assertEqual(s.post(addr+"/action",data=data,headers={"Origin":"https://foreign.example"},timeout=5).status_code,403)
                self.assertEqual(s.post(addr+"/action",data=data,headers={"Origin":"null","Sec-Fetch-Site":"cross-site"},timeout=5).status_code,403)
                headers={"Origin":"null","Sec-Fetch-Site":"same-origin"}
                response=s.post(addr+"/action",data=data,headers=headers,timeout=5)
                self.assertEqual(response.status_code,200)
                for flag in ("Secure","HttpOnly","SameSite=Strict"):self.assertIn(flag,response.headers["Set-Cookie"])
                token=next(iter(dash.sessions.values()))
                response=s.get(addr+"/chats",timeout=5)
                self.assertIn("&lt;script&gt;",response.text)
                self.assertNotIn("<script>",response.text)
                self.assertNotIn("gsk_secret_never_echo",s.get(addr+"/providers",timeout=5).text)
                fields=dict(action="preferences",csrf=token,instructions="Explain briefly",budget="2500",smart="1",titles="1")
                self.assertEqual(s.post(addr+"/action",data={**fields,"csrf":"bad"},headers=headers,timeout=5).status_code,403)
                self.assertEqual(s.post(addr+"/action",data=fields,timeout=5).status_code,200)
                self.assertEqual(cfg.get("instructions"),"Explain briefly")
                self.assertEqual(cfg.get("context_chars"),2500)
                self.assertEqual(s.get(addr+"/wifi",timeout=5).status_code,200)
                # New native app setup goes through real authenticated HTTPS.
                from pi84 import app_setup
                fields=dict(action="app_setup",csrf=token,app="email",provider="icloud",
                            username="test@example.com",password="private-test-app-password")
                self.assertEqual(s.post(addr+"/action",data={**fields,"csrf":"bad"},timeout=5).status_code,403)
                self.assertEqual(app_setup.read(cfg.path.parent,"email"),{})
                response=s.post(addr+"/action",data=fields,headers=headers,timeout=5)
                self.assertEqual(response.status_code,200)
                self.assertIn("Setup saved",response.text)
                self.assertNotIn(fields["password"],response.text)
                self.assertEqual(app_setup.read(cfg.path.parent,"email")["password"],fields["password"])
                for route in ("/apps","/storage","/help"):
                    response=s.get(addr+route,timeout=5)
                    self.assertEqual(response.status_code,200)
                    self.assertNotIn(fields["password"],response.text)
                forget=dict(action="app_forget",csrf=token,app="email")
                self.assertEqual(s.post(addr+"/action",data=forget,timeout=5).status_code,400)
                self.assertEqual(s.post(addr+"/action",data={**forget,"confirm":"1"},timeout=5).status_code,200)
                self.assertEqual(app_setup.read(cfg.path.parent,"email"),{})
                self.assertEqual(s.post(addr+"/action",data=dict(action="logout",csrf=token),headers=headers,timeout=5).status_code,200)
                self.assertIn("Sign in",s.get(addr+"/",timeout=5).text)
            finally:dash.stop();s.close()
    def test_pin_attempt_limit_and_leading_zeros(self):
        with tempfile.TemporaryDirectory() as d,patch("pi84.dashboard.secrets.randbelow",return_value=42):
            cfg=Config(Path(d)/"cfg")
            dash=Dashboard(cfg,object(),"127.0.0.1",0,tls=False)
            try:
                self.assertEqual(dash.password,"000042")
                self.assertIn("PIN: 000042",dash.info())
                data=dict(action="login",csrf=dash.login_token,password="999999")
                for _ in range(5):
                    self.assertEqual(requests.post(dash.origin+"/action",data=data,timeout=5).status_code,401)
                self.assertTrue(dash.expired())
                self.assertEqual(requests.post(dash.origin+"/action",data={**data,"password":dash.password},timeout=5).status_code,403)
            finally:dash.stop()
    def test_tls_expiry(self):
        with tempfile.TemporaryDirectory() as d:
            cfg=Config(Path(d)/"cfg")
            dash=Dashboard(cfg,object(),"127.0.0.1",0,tls=False,lifetime=.01)
            try:
                time.sleep(.03)
                self.assertTrue(dash.expired())
                self.assertEqual(requests.get(dash.origin,timeout=2).status_code,403)
            finally:dash.stop()

class RollbackTests(unittest.TestCase):
    def test_retained_path_and_bridge_reject_probation(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);releases=base/"releases";releases.mkdir()
            old=releases/"0.3.4";new=releases/"0.4.0"
            for path in (old,new):path.mkdir();(path/"VERSION").write_text(path.name)
            record=base/"previous.json";rollback.remember(old,new,record)
            self.assertEqual(rollback.candidate(new,releases,record),old)
            (old/"unsafe").symlink_to(new/"VERSION")
            self.assertIsNone(rollback.candidate(new,releases,record))
            (old/"unsafe").unlink()
            bridge=manual_ota.ManualOTA(new,base/"bridge")
            token="a"*32
            with patch.object(rollback,"candidate",return_value=old),patch("manual_ota.subprocess.run"):
                ota.atomic_json(bridge.request,{"id":token,"action":"rollback"})
                self.assertIsNone(bridge.poll(True));self.assertEqual(ota.read_json(bridge.response)["state"],"busy")
                token="b"*32;ota.atomic_json(bridge.request,{"id":token,"action":"rollback"})
                self.assertIsNone(bridge.poll(False));self.assertEqual(ota.read_json(bridge.response)["state"],"ready")
                ota.atomic_json(bridge.request,{"id":token,"action":"apply"})
                self.assertEqual(bridge.poll(False),old)
    def test_old_bootstrap_fails_closed(self):
        with patch.dict(os.environ,{"PI84_ROLLBACK_BRIDGE":""}):
            self.assertEqual(remote_update.check(threading.Event(),lambda:None,directory="/unused",action="rollback"),("bootstrap_required",None))

if __name__=="__main__":unittest.main()
