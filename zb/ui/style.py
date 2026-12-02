"""Stylesheet (Amendment C §C2.8): token block per theme + one rule set. Colour is data and state; chrome is mono."""
from zb.ui.tokens import css_defines

RULES = """
window.zb, window.zb label, window.zb button, window.zb entry, window.zb spinbutton, window.zb dropdown, popover, .zb-dialog {
  font-family: "Inter","Adwaita Sans","Ubuntu Sans","Cantarell",sans-serif; }
window.zb, popover, .zb-dialog { font-size: 14px; }
window.zb { background: @zb_base; color: @zb_ink; }
window.zb *:focus-visible { outline: 2px solid @zb_focus; outline-offset: 1px; }
.v, .big, .membig, .mainscore, .chip, .zb-num, .zb-num-l, .zb-tile-v, .mmv, .cmp, .result, .table { font-feature-settings: "tnum" 1; }
.zb-display { font-size: 28px; font-weight: 700; }
.zb-display-s { font-size: 22px; font-weight: 700; }
.zb-title { font-size: 20px; font-weight: 600; }
.zb-heading { font-size: 15px; font-weight: 600; }
.zb-strong { font-weight: 600; }
.zb-label { font-size: 13px; font-weight: 500; }
.zb-num { font-size: 13px; font-weight: 500; }
.zb-num-l { font-size: 20px; font-weight: 600; }
.zb-caption { font-size: 12px; color: @zb_muted; }
.zb-tick { font-size: 11px; font-weight: 500; color: @zb_muted; }
.zb-mono, .table, textview.zb-mono { font-family: "Ubuntu Sans Mono","Adwaita Mono","DejaVu Sans Mono",monospace; font-size: 13px; }
.zb-muted, .k { color: @zb_muted; }
.zb-ink2 { color: @zb_ink2; }
.v { font-weight: 600; }

/* header + navigation */
headerbar.zb-header { background: @zb_header; min-height: 46px; box-shadow: inset 0 -1px @zb_line; }
.zb-nav { background: @zb_header; padding: 6px 3px; border-right: 1px solid @zb_line; }
.zb-nav button.zb-navitem { min-width: 56px; min-height: 44px; padding: 2px 0; margin: 1px 0; border-radius: 8px; background: none; color: @zb_muted; box-shadow: none; }
.zb-nav button.zb-navitem.zb-navutil { min-height: 32px; }
.zb-nav button.zb-navitem:hover { background: alpha(@zb_ink, .06); color: @zb_ink2; }
.zb-nav button.zb-navitem:checked { background: @zb_raised; color: @zb_ink; box-shadow: inset 2px 0 @zb_accent; }
.zb-nav .zb-navlabel { font-size: 11px; font-weight: 500; }
.zb-nav .zb-navdot { min-width: 6px; min-height: 6px; border-radius: 99px; }
.zb-navdot.dot-rec, .zb-navdot.dot-crit { background: @zb_crit; }
.zb-navdot.dot-warn { background: @zb_warn; }
.zb-navdot.dot-info { background: @zb_ink; }
.zb-navdot.dot-accent { background: @zb_accent; }
.zb-navsep { min-height: 1px; background: @zb_line; margin: 4px 8px; }
window.zb.narrow .zb-nav button.zb-navitem { min-width: 40px; }
window.zb.narrow .zb-navlabel { font-size: 0; }

/* chips */
button.zb-chip, label.zb-chip, .chip { font-size: 13px; font-weight: 500; padding: 2px 10px; min-height: 28px; border-radius: 999px;
  background: @zb_surface; color: @zb_ink2; border: 1px solid @zb_line; box-shadow: none; }
button.zb-chip:hover { background: @zb_raised; }
button.zb-chip.warn, label.zb-chip.warn { background: @zb_warn_tint; color: @zb_warn_tint_fg; border-color: alpha(@zb_warn,.55); }
button.zb-chip.recording, .recording { color: @zb_crit; font-weight: 600; }
button.zb-chip.lock { color: @zb_muted; }
label.zb-chip.dim, .dim { opacity: .6; }
.zb-badge { font-size: 11px; font-weight: 700; min-width: 16px; min-height: 16px; padding: 0 4px; border-radius: 99px;
  background: @zb_warn; color: @zb_on_warn; }
.zb-badge.crit { background: @zb_crit; color: @zb_on_crit; }

/* limits row + automation */
label.zb-pill { font-size: 12px; font-weight: 600; padding: 2px 9px; border-radius: 999px; color: @zb_muted; border: 1px solid @zb_ctl; }
label.zb-pill.on.sev-crit { background: @zb_crit; border-color: @zb_crit; color: @zb_on_crit; }
label.zb-pill.on.sev-warn { background: @zb_warn; border-color: @zb_warn; color: @zb_on_warn; }
label.zb-pill.on.sev-info { background: @zb_raised; border-color: @zb_ink2; color: @zb_ink; }
.zb-limits.unknown label.zb-pill { opacity: .5; }

/* warning lane */
.zb-lane-row { min-height: 30px; padding: 0 6px 0 10px; border-radius: 8px; font-weight: 600; }
.zb-lane-row.crit { background: @zb_crit_tint; color: @zb_crit_tint_fg; border: 1px solid alpha(@zb_crit,.65); }
.zb-lane-row.warn { background: @zb_warn_tint; color: @zb_warn_tint_fg; border: 1px solid alpha(@zb_warn,.55); }
.zb-lane-row.info { background: @zb_info_tint; color: @zb_ink; border: 1px solid @zb_line; }
.zb-lane-row button { min-height: 24px; padding: 0 10px; font-size: 13px; font-weight: 600; background: alpha(@zb_ink,.08); color: inherit; box-shadow: none; }
.zb-lane-row .zb-since { font-weight: 400; opacity: .8; font-size: 12px; }

/* dock */
.zb-dock { background: @zb_base; padding: 8px; border-right: 1px solid @zb_line; }
.zb-group, .group { background: @zb_surface; border: 1px solid @zb_line; border-radius: 10px; padding: 8px 10px; }
.zb-group-title, .gtitle { font-size: 12px; font-weight: 600; color: @zb_ink2; }
.zb-group-summary { font-size: 12px; color: @zb_muted; }
.zb-sevdot { min-width: 6px; min-height: 6px; border-radius: 99px; }
.zb-sevdot.warn { background: @zb_warn; } .zb-sevdot.crit { background: @zb_crit; }
.foldhdr { padding: 0 2px; min-height: 26px; background: none; box-shadow: none; }
.zb-dock button { min-height: 30px; padding-left: 6px; padding-right: 6px; }
.zb-dock .zb-seg > button, .zb-dock .zb-seg > togglebutton, .zb-dock .zb-seg > menubutton > button { padding: 0 6px; min-height: 26px; }
.zb-dock { min-width: 312px; }
.zb-dock entry { min-height: 30px; }

/* segmented */
.zb-seg { background: @zb_base; border: 1px solid @zb_ctl; border-radius: 6px; padding: 1px; }
.zb-seg > button, .zb-seg > togglebutton { min-height: 26px; padding: 0 10px; border-radius: 5px; background: none; color: @zb_ink2;
  font-size: 13px; font-weight: 500; box-shadow: none; border: none; }
.zb-seg > button:hover, .zb-seg > togglebutton:hover { background: alpha(@zb_ink, .06); }
.zb-seg > button:checked, .zb-seg > togglebutton:checked, .zb-seg > button.on, .zb-seg > button.seg-on {
  background: @zb_raised; color: @zb_ink; font-weight: 600; box-shadow: inset 0 0 0 1px @zb_ctl; }
.zb-seg > button:disabled { opacity: .4; }
button.seg { background: @zb_base; border: 1px solid @zb_ctl; color: @zb_ink2; font-weight: 500; box-shadow: none; }
button.seg.seg-on { background: @zb_raised; color: @zb_ink; font-weight: 600; box-shadow: inset 0 0 0 1px @zb_ink2; }
button.seg.seg-full.seg-on { box-shadow: inset 0 0 0 1px @zb_ink2, inset 0 -2px @zb_fan; }

/* state chip */
.zb-statechip { font-size: 12px; color: @zb_muted; padding: 2px 6px; border-radius: 6px; }
.zb-statechip.applied { color: @zb_ink; }
.zb-statechip.refused { background: @zb_crit_tint; color: @zb_crit_tint_fg; }
.zb-statechip.mismatch { background: @zb_warn_tint; color: @zb_warn_tint_fg; }

/* cards, tiles, tables, placeholders */
.zb-card { background: @zb_surface; border: 1px solid @zb_line; border-radius: 10px; padding: 12px; }
.zb-tile { background: @zb_base; border: 1px solid @zb_line; border-radius: 6px; padding: 8px 10px; }
.zb-tile-k { font-size: 12px; color: @zb_muted; }
.zb-tile-v { font-size: 20px; font-weight: 600; }
columnview.zb-table, columnview.data-table { background: @zb_surface; }
columnview.zb-table > header > button, .zb-th { font-size: 13px; font-weight: 500; color: @zb_muted; }
.zb-td-num { font-feature-settings: "tnum" 1; }
.zb-empty, .zb-error, .zb-wait { padding: 24px; }
.zb-empty image, .zb-wait image { color: @zb_muted; }
.zb-error image { color: @zb_crit; }
button.zb-primary, button.suggested-action { background: @zb_accent; color: @zb_on_accent; font-weight: 600; }
button.destructive-action { background: @zb_crit; color: @zb_on_crit; }
switch:checked { background: @zb_ink2; } switch:checked > slider { background: @zb_base; }
scale trough highlight { background: @zb_ink2; }
.zb-better, .better { color: @zb_ok; font-weight: 600; }
.zb-worse, .worse { color: @zb_crit; font-weight: 600; }
.zb-noise, .noise { color: @zb_muted; }
.zb-invalid, .invalid { color: @zb_crit; font-weight: 600; }
.warnbar { background: @zb_warn_tint; color: @zb_warn_tint_fg; border-radius: 8px; padding: 6px 8px; }
.okbar { background: @zb_info_tint; border-radius: 8px; padding: 6px 8px; }
.cmp { font-size: 13px; padding: 2px 8px; }
.cmp-h { font-weight: 600; color: @zb_muted; border-bottom: 1px solid @zb_line; }
.cmp-base { background: @zb_raised; }
.result { font-size: 14px; font-weight: 600; padding: 8px 10px; border-radius: 8px; background: @zb_surface; }
.mainscore, .zb-score { font-size: 28px; font-weight: 700; }
.badge { border-radius: 6px; padding: 3px 8px; font-weight: 600; font-size: 12px; color: @zb_muted; border: 1px solid @zb_ctl; }
.badge.on { background: @zb_warn; color: @zb_on_warn; border-color: @zb_warn; }
.badge.on.b-red { background: @zb_crit; color: @zb_on_crit; border-color: @zb_crit; }
.big { font-size: 20px; font-weight: 700; }
.membig { font-size: 20px; font-weight: 700; }
.hot, .chip.hot { color: @zb_crit; }
levelbar.mem block.filled { background: @zb_mem; }
levelbar.mem.warn block.filled { background: @zb_warn; }
levelbar.mem.crit block.filled { background: @zb_crit; }
.mmh { color: @zb_muted; font-size: 12px; }
.mmk { font-size: 13px; font-weight: 600; }
.mmv { font-size: 13px; font-weight: 500; }
.mm-w, .s-w { color: @zb_power; } .mm-tc, .s-tc { color: @zb_tc; } .mm-tb, .s-tb { color: @zb_tb; }
.mm-peff, .s-p { color: @zb_clock; } .s-e { color: @zb_clock2; } .mm-ram, .s-ram { color: @zb_mem; }
.mm-zc0, .s-probe { color: @zb_probe; } .mm-zcr, .s-f1 { color: @zb_fan; } .s-f2 { color: @zb_fan2; } .s-vcore { color: @zb_volt; }
togglebutton.series { font-size: 13px; padding: 0 10px; min-height: 26px; background: @zb_base; border: 1px solid @zb_ctl; color: @zb_muted; box-shadow: none; }
togglebutton.series:checked { background: @zb_raised; color: @zb_ink; font-weight: 600; }
.zb-obdot { min-width: 8px; min-height: 8px; border-radius: 99px; background: @zb_ctl; }
.zb-obdot.on { background: @zb_accent; }
.zb-palette row:selected { background: @zb_raised; box-shadow: inset 2px 0 @zb_accent; color: @zb_ink; }
.zb-graphcard { padding: 4px; }
.zb-cathdr { min-height: 30px; padding: 0 6px; border-radius: 6px; }
.zb-catsev { font-size: 12px; font-weight: 600; padding: 0 6px; border-radius: 99px; }
.zb-catsev.warn { background: @zb_warn; color: @zb_on_warn; } .zb-catsev.crit { background: @zb_crit; color: @zb_on_crit; }
.zb-sensgrid > * { min-height: 26px; }
.zb-sensgrid > label:hover { background: alpha(@zb_ink, .03); }
.zb-senshdr { border-bottom: 1px solid @zb_line; min-height: 28px; }
.zb-v-warn { color: @zb_warn; } .zb-v-crit { color: @zb_crit; }
button.zb-pinbtn { min-height: 22px; min-width: 22px; padding: 0; color: @zb_muted; }
button.zb-pinbtn:checked { color: @zb_accent; background: none; }
window.zb.no-motion * { transition: none; animation: none; }
window.zb.hc .zb-group, window.zb.hc .zb-card { border-color: @zb_ctl; }
"""


def css(theme='dark'):
    return css_defines(theme) + '\n' + RULES


CSS = css('dark')          # legacy name
