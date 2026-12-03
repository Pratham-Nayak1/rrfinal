def find(connection, name):
    query = f"SELECT * FROM users WHERE name = '{name}'"
    return connection.execute(query)
