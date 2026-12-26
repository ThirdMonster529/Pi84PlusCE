"""Check menu routing tables and navigation helpers in the actual calculator source."""
import ctypes
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

SRC=(Path(__file__).resolve().parents[1]/"calculator/src/main.c").read_text()


@unittest.skipUnless(shutil.which("cc"),"host C compiler required")
class MenuNavigation(unittest.TestCase):
    def test_route_tables_and_back_paths(self):
        screen=re.search(r"typedef enum \{ SCREEN_CHAT,.*?\} screen_t;",SRC).group()
        ids=re.search(r"typedef enum \{\s*MENU_EXIT,.*?\} menu_item_t;",SRC,re.S).group()
        groups=SRC[SRC.index("typedef enum { G_WIFI"):SRC.index("#define MENU_VISIBLE")]
        groups=groups.replace("static const char *const group_titles", "const char *const group_titles")
        with tempfile.TemporaryDirectory() as d:
            c=Path(d)/"nav.c";so=Path(d)/"nav.so"
            c.write_text("#include <stdint.h>\n"+screen+"\n"+ids+"\n"
                         "static screen_t screen,menu_parent; static uint8_t menu_select,menu_top; static char notice[8];\n"
                         +groups+"\n"
                         "int action(int g,int i){return groups[g][i];}\n"
                         "int count(int g){menu_group=g;return menu_count();}\n"
                         "int group_back(int g,int parent){open_group(g,parent);return menu_parent;}\n"
                         "int direct_back(int parent){menu_group=G_DIRECT;menu_parent=parent;return menu_leaf_back();}\n"
                         "int menu_screen(void){return SCREEN_MENU;}\n"
                         "int ai_screen(void){return SCREEN_AI_HOME;}\n"
                         "int settings_screen(void){return SCREEN_SETTINGS;}\n"
                         "int ssh(void){return MENU_SSH;}\n")
            subprocess.run(["cc","-shared","-fPIC","-Wall","-Wextra","-Werror",str(c),"-o",str(so)],check=True)
            lib=ctypes.CDLL(str(so))
            for g,n in enumerate((4,2,2,3,1,1,3,4,9,8)):
                self.assertEqual(lib.count(g),n)
                actions=[lib.action(g,i) for i in range(n)]
                self.assertEqual(len(set(actions)),n)
                self.assertEqual(lib.action(g,n),255)
                self.assertEqual(lib.ssh() in actions,g==3)
            self.assertEqual(lib.count(10),0)
            self.assertEqual(lib.group_back(2,lib.settings_screen()),lib.settings_screen())
            self.assertEqual(lib.group_back(6,lib.ai_screen()),lib.ai_screen())
            self.assertEqual(lib.direct_back(lib.ai_screen()),lib.ai_screen())
    def test_core_hubs_and_terminal_route(self):
        self.assertIn('{"AI Assistant","Camera","Apps","App Store","Help","Settings","Power","Exit Pi84"}',SRC)
        self.assertIn('{"Continue chat","New chat","Saved chats","Chat tools","AI settings","Usage & limits"}',SRC)
        self.assertIn('case MENU_SSH:',SRC)
        self.assertIn('activate_menu(i==1?MENU_NEW:i==2?MENU_SAVED:MENU_USAGE)',SRC)
        self.assertIn('open_group(G_EDIT,SCREEN_EDIT)',SRC)


if __name__=="__main__":unittest.main()
