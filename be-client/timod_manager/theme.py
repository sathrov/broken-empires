"""Custom ttkbootstrap theme for the Broken Empires Connector.

Defines the 'brokenempires' dark theme using the website color palette
(medieval-fantasy, warm earthy tones). Must be imported before creating
the ttkbootstrap Window so USER_THEMES is populated at load time.
"""

from ttkbootstrap.themes.user import USER_THEMES

# Website color reference (from tokens.css):
#   --ink:   #161311  (darkest background)
#   --ash:   #2a2320  (secondary dark / input backgrounds)
#   --bone:  #f3efe6  (primary text, off-white/cream)
#   --sand:  #e4d8c6  (secondary/muted text)
#   --rust:  #a4422b  (dark accent, gradients, hover)
#   --ember: #d45a3c  (primary accent, buttons, highlights, focus)
#   --moss:  #4b5b3a  (success/positive, dark olive green)
#   --steel: #7b6f66  (muted/disabled text)

USER_THEMES["brokenempires"] = {
    "type": "light",
    "colors": {
        "primary": "#2a2320",     # ash — buttons, dark on parchment
        "secondary": "#564e47",   # dark steel — secondary actions (good contrast on parchment)
        "success": "#4b5b3a",     # moss — positive indicators
        "info": "#564e47",        # dark steel — informational (good contrast on parchment)
        "warning": "#d4893c",     # warm orange (derived)
        "danger": "#a4422b",      # rust — danger/stop buttons, cohesive with palette
        "light": "#c4b9aa",       # lighter parchment variant
        "dark": "#161311",        # ink — dark variant
        "bg": "#c4b9aa",          # warm parchment background
        "fg": "#161311",          # ink — dark text
        "selectbg": "#a4422b",    # rust — selection accent
        "selectfg": "#f3efe6",    # bone — selected text
        "border": "#8a8175",      # darker parchment — visible borders
        "inputfg": "#161311",     # ink — dark input text
        "inputbg": "#bbb2a4",     # slightly lighter than bg — inputs raised
        "active": "#8a8175",      # darker parchment — pressed state
    },
}