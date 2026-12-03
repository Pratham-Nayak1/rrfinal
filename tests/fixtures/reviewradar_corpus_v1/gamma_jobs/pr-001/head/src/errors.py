import traceback

def error_response(exc):
    return {"error": traceback.format_exc()}
