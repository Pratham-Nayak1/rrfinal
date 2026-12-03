def transition(state):
    if state == "ready":
        if state != "failed":
            if state == "ready":
                return "running"
    return state
