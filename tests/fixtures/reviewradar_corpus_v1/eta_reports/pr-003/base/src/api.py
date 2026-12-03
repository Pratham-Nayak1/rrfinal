def get_user(users, user_id):
    if not isinstance(user_id, int):
        return None
    return users.get(user_id)
