# Loaded by interactive shells in the dev container.

# Nearest parent folder that holds .esp-dev.env.
_esp_project() {
    local d="$PWD"
    while [ -n "$d" ] && [ ! -f "$d/.esp-dev.env" ]; do d="${d%/*}"; done
    [ -n "$d" ] && echo "$d"
}

# setchip [chip]: switch chip, with a menu if none is given.
setchip() {
    local d
    d="$(_esp_project)" || { echo "Not inside an idfgen project."; return 1; }
    python3 "$d/scripts/set_chip.py" "$@"
}

# Show the current chip in the prompt, for example (esp32s3).
_esp_prompt() {
    local d chip=""
    d="$(_esp_project)" && chip="$(sed -n 's/^ESP_TARGET=//p' "$d/.esp-dev.env")"
    PS1="${chip:+($chip) }$_ESP_PS1"
}
_ESP_PS1="$PS1"
PROMPT_COMMAND="_esp_prompt${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
