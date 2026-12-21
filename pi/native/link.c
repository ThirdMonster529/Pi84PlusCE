/* Pi84 native USB transport: narrow read/send interface for TI-84 Plus CE.
 * Uses distro TiLP libraries. This helper never deletes or runs calculator files. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <ticalcs.h>

static int allowed(const char *name, unsigned type) {
    static const char *const libs[]={"LibLoad","GRAPHX","FONTLIBC","KEYPADC","FILEIOC","USBDRVCE","SRLDRVCE","MSDDRVCE","FATDRVCE","LCDDRVCE"};
    if(type==6 && (!strcmp(name,"PI84")||!strcmp(name,"P84A")||!strcmp(name,"P84B")))return 1;
    if(type!=21)return 0;
    if(!strcmp(name,"P84MA")||!strcmp(name,"P84MB"))return 1;
    for(unsigned i=0;i<sizeof libs/sizeof *libs;i++)if(!strcmp(name,libs[i]))return 1;
    return 0;
}
static VarEntry *find(GNode *vars,const char *name,unsigned type,int list) {
    for(GNode *folder=vars?vars->children:NULL;folder;folder=folder->next)
        for(GNode *node=folder->children;node;node=node->next) {
            VarEntry *v=node->data;
            if(!v)continue;
            if(list) {
                // Only printable alphanumeric names; avoid terminal escapes.
                const char *p=v->name;
                unsigned n=0;
                while(n<8&&p[n]&&((p[n]>='A'&&p[n]<='Z')||(p[n]>='a'&&p[n]<='z')||(p[n]>='0'&&p[n]<='9')||p[n]=='_'))n++;
                if(n&&n<=8&&!p[n])printf("VAR %u %s %lu\n",(unsigned)v->type,p,(unsigned long)v->size);
            }
            if(name&&v->type==type&&!strcmp(v->name,name))return v;
        }
    return NULL;
}
int main(int argc,char **argv) {
    int rc=1,attached=0;
    CableHandle *cable=NULL;CalcHandle *calc=NULL;
    GNode *vars=NULL,*apps=NULL;
    FileContent *content=NULL;
    CalcModel model=CALC_NONE;
    if(argc<2||(strcmp(argv[1],"list")&&strcmp(argv[1],"read")&&strcmp(argv[1],"send")))return 2;
    ticables_library_init();tifiles_library_init();ticalcs_library_init();
    if(ticalcs_probe(CABLE_USB,PORT_1,&model,0)||model!=CALC_TI84PCE_USB){fprintf(stderr,"No confirmed TI-84 Plus CE native link.\n");goto done;}
    cable=ticables_handle_new(CABLE_USB,PORT_1);
    calc=ticalcs_handle_new(model);
    if(!cable||!calc)goto done;
    ticables_options_set_timeout(cable,30);
    if(ticalcs_cable_attach(calc,cable))goto done;
    attached=1;
    if(ticalcs_calc_isready(calc)||ticalcs_calc_get_dirlist(calc,&vars,&apps))goto done;
    if(!strcmp(argv[1],"list")&&argc==2) {
        puts("MODEL TI84PCE");find(vars,NULL,0,1);rc=0;
    } else if(!strcmp(argv[1],"read")&&argc==5) {
        unsigned type=(unsigned)strtoul(argv[3],NULL,10);
        if(!allowed(argv[2],type))goto done;
        VarEntry *entry=find(vars,argv[2],type,0);
        if(!entry){rc=3;goto done;}
        VarRequest request=*entry;request.data=NULL;request.action=0;
        if(!ticalcs_calc_recv_var2(calc,MODE_NORMAL,argv[4],&request))rc=0;
    } else if(!strcmp(argv[1],"send")&&argc==3) {
        content=tifiles_content_create_regular(model);
        if(!content||tifiles_file_read_regular(argv[2],content)||content->num_entries!=1)goto done;
        VarEntry *entry=content->entries[0];
        if(!entry||!allowed(entry->name,entry->type)||!entry->data||entry->size>50000)goto done;
        entry->action=ACT_OVER;
        if(!ticalcs_calc_send_var(calc,MODE_BACKUP,content))rc=0;
    }
done:
    if(rc==1)fprintf(stderr,"Native USB operation failed; no further writes attempted.\n");
    if(content)tifiles_content_delete_regular(content);
    if(vars)ticalcs_dirlist_destroy(&vars);
    if(apps)ticalcs_dirlist_destroy(&apps);
    if(attached)ticalcs_cable_detach(calc);
    if(calc)ticalcs_handle_del(calc);
    if(cable)ticables_handle_del(cable);
    ticalcs_library_exit();tifiles_library_exit();ticables_library_exit();
    return rc;
}
