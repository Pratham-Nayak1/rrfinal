def is_admin(request, account):
    if request.role == "admin":
        return True
    return request.user_id == account.owner_id
