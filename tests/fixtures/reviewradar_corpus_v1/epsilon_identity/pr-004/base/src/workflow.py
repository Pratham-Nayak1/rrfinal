def transition(state):
    if state == "ready":
        return "running"
    return state
