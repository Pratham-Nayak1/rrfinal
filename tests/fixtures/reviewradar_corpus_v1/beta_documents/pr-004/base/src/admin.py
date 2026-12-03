def is_admin(request, account):
    return request.user_id == account.owner_id
