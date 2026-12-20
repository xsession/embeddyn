/* LVGL 9 names on the LVGL 9.0 pre-releases that still use the 8.x ones (lv_btn, lv_img, lv_disp): ui.c is written
 * for LVGL 9, so it builds against a released LVGL on the real board and against such a snapshot here. */
#ifndef EMBEDDYN_LV_COMPAT_H
#define EMBEDDYN_LV_COMPAT_H
#include "lvgl.h"
#if defined(__has_include)
#if __has_include("src/disp/lv_disp.h")
#define lv_display_t lv_disp_t
#define lv_display_create lv_disp_create
#define lv_display_set_flush_cb lv_disp_set_flush_cb
#define lv_display_flush_ready lv_disp_flush_ready
#define lv_display_flush_is_last lv_disp_flush_is_last
#define lv_display_set_buffers lv_disp_set_draw_buffers
#define lv_display_get_default lv_disp_get_default
#define lv_display_set_theme lv_disp_set_theme
#define LV_DISPLAY_RENDER_MODE_PARTIAL LV_DISP_RENDER_MODE_PARTIAL
#define lv_screen_active lv_scr_act
#define lv_obj_remove_flag lv_obj_clear_flag
#define lv_button_create lv_btn_create
#define lv_buttonmatrix_create lv_btnmatrix_create
#define lv_image_create lv_img_create
#define lv_image_set_src lv_img_set_src
#define lv_imagebutton_create lv_imgbtn_create
#endif
#endif
#endif
