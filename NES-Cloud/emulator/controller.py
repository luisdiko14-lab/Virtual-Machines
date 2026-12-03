"""NES controller names shared with the JSNES browser client."""

KEY_BINDINGS = {
    "ArrowUp": "BUTTON_UP",
    "ArrowDown": "BUTTON_DOWN",
    "ArrowLeft": "BUTTON_LEFT",
    "ArrowRight": "BUTTON_RIGHT",
    "KeyZ": "BUTTON_A",
    "KeyX": "BUTTON_B",
    "Enter": "BUTTON_START",
    "ShiftRight": "BUTTON_SELECT",
}


def controller_config() -> dict[str, object]:
    return {
        "player": 1,
        "buttons": KEY_BINDINGS,
        "touch": True,
        "gamepad": True,
    }