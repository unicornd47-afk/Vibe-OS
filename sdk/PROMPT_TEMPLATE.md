# Prompt snippet for Qwen / vibe-agent (vibe_app.h micro-apps)

Paste into the agent system prompt or the build task.

---
Build native Vibe apps with the header "vibe_app.h" (already on the include path). Write ONE file main.c, libc only, C99.
Shape (copy exactly):

    #include "vibe_app.h"
    static int act_NAME(vibe_ctx *c) {
        long long n;
        char s[128];
        if (vibe_arg_int(c, "n", VIBE_REQ, 1, 100, &n)) return 1;                   /* required int with range */
        if (vibe_arg_str(c, "text", "default", s, sizeof s)) return 1;             /* NULL default = required */
        vibe_obj_begin(&c->res);                                                   /* result = ONE JSON value */
        vibe_kv_int(&c->res, "answer", n); vibe_kv_str(&c->res, "text", s); vibe_kv_bool(&c->res, "ok", 1);
        vibe_obj_end(&c->res);
        vibe_ui_metrics_begin(c); vibe_ui_metric_int(c, "Answer", n, NULL); vibe_ui_metrics_end(c);  /* optional UI */
        return 0;                                    /* errors: return vibe_fail(c, "message %d", x); */
    }
    static const vibe_app APP = {"my-id", "My App", "1.0.0", "One sentence."};
    static const vibe_action ACTIONS[] = {{"name", "Title", "n:int[1..100]=5! text:str=hi", act_NAME}};
    VIBE_MAIN(APP, ACTIONS)

Rules: never printf to stdout (vibe_main prints the JSON); arrays: vibe_key(&c->res,"list"); vibe_arr_begin(&c->res);
vibe_v_int(&c->res, x); ... vibe_arr_end(&c->res); commas are automatic; free what you malloc and check for NULL (return
vibe_fail(c,"out of memory")); table UI: vibe_ui_table_begin(c,"col1","col2",NULL); per row vibe_ui_row_begin(c);
vibe_ui_cell_int(c,v); vibe_ui_cell_str(c,s); vibe_ui_row_end(c); then vibe_ui_table_end(c). Other blocks: vibe_ui_heading,
vibe_ui_text, vibe_ui_form(c,"action","Button","param dsl"). Param DSL: name:int|num|str|bool[min..max]=default! (! = required).
After build_static_app the app is the tool capp_<id>(action, args) and has a page at /c-apps/<id>/.
---
