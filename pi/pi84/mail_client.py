"""Bounded native mail commands. TLS certificate verification always enabled."""
import re
import ssl
import smtplib
import imaplib
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default
from email.utils import parseaddr
from . import app_setup

class MailError(ValueError):pass

def _cfg(root):
    try:c=app_setup.read(root,"email")
    except (OSError,ValueError):raise MailError("Invalid saved email configuration. Open Local dashboard.") from None
    if not c:raise MailError("Set up Email in Local dashboard > Official apps.")
    return c

def _address(value):
    if not re.fullmatch(r"[^\s<>@,;]{1,128}@[^\s<>@,;]{1,128}",value or ""):raise MailError("Enter a single valid email address.")
    return value

def _plain(s,limit=3000):
    return str(s).encode("ascii","replace").decode().replace("\r"," ").replace("\x00","")[:limit]

def inbox(root,uid=None):
    c=_cfg(root)
    try:
        with imaplib.IMAP4_SSL(c["host"],993,ssl_context=ssl.create_default_context(),timeout=8) as client:
            client.login(c["username"],c["password"])
            status,_=client.select("INBOX",readonly=True)
            if status!="OK":raise MailError("Could not open inbox.")
            if uid is not None:
                if not re.fullmatch(r"[0-9]{1,10}",str(uid)):raise MailError("Invalid message ID.")
                status,rows=client.uid("fetch",str(uid),"(BODY.PEEK[]<0.32768>)")
                if status!="OK":raise MailError("Could not read this email.")
                for item in rows:
                    if not isinstance(item,tuple):continue
                    msg=message_from_bytes(item[1],policy=default)
                    part=msg.get_body(preferencelist=("plain",))
                    return {"subject":_plain(msg.get("Subject","(no subject)"),120),"sender":_plain(parseaddr(str(msg.get("Reply-To") or msg.get("From","")))[1],256),"body":_plain(part.get_content() if part else "(No plain text body)")}
                raise MailError("Message unavailable. Refresh inbox.")
            # Search results bounded by a sequence range, not entire mailbox.
            status,num=client.status("INBOX","(MESSAGES)")
            count=int(re.search(rb"MESSAGES (\d+)",num[0]).group(1)) if status=="OK" and num and re.search(rb"MESSAGES (\d+)",num[0]) else 0
            if not count:return []
            status,rows=client.fetch(f"{max(1,count-9)}:{count}","(UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
            if status!="OK":raise MailError("Could not list inbox.")
            result=[]
            for item in rows:
                if not isinstance(item,tuple):continue
                uid=re.search(rb"\bUID (\d+)",item[0])
                if not uid:continue
                msg=message_from_bytes(item[1],policy=default)
                result.append({"uid":uid.group(1).decode(),"subject":_plain(msg.get("Subject","(no subject)"),80),"sender":_plain(msg.get("From",""),60)})
            return result[::-1][:10]
    except MailError:raise
    except imaplib.IMAP4.error:raise MailError("Email authentication or IMAP failed. Check the app password in Local dashboard.") from None
    except (OSError,TimeoutError,ValueError,TypeError,KeyError):raise MailError("Mail service unavailable. Check Wi-Fi and account setup.") from None

def send(root,to,subject,body):
    c=_cfg(root)
    to=_address(to);sender=_address(c["username"])
    if not isinstance(subject,str) or not 1<=len(subject)<=120 or any(ord(x)<32 for x in subject):raise MailError("Enter a subject up to 120 characters.")
    if not isinstance(body,str) or not 1<=len(body)<=480:raise MailError("Enter a message up to 480 characters.")
    if not c.get("smtp") or c.get("port") not in (465,587):raise MailError("Configure sending in Local dashboard first.")
    message=EmailMessage();message["From"]=sender;message["To"]=to;message["Subject"]=subject;message.set_content(body)
    ctx=ssl.create_default_context()
    try:
        if c["port"]==465:
            with smtplib.SMTP_SSL(c["smtp"],465,context=ctx,timeout=8) as client:
                client.login(sender,c["password"]);client.send_message(message)
        else:
            with smtplib.SMTP(c["smtp"],587,timeout=8) as client:
                client.ehlo();client.starttls(context=ctx);client.ehlo();client.login(sender,c["password"]);client.send_message(message)
    except (smtplib.SMTPException,OSError,ValueError,KeyError):raise MailError("Send result unknown or mail rejected. Check your mailbox before retrying.") from None
    return "Submitted to mail server. Delivery is not confirmed."
