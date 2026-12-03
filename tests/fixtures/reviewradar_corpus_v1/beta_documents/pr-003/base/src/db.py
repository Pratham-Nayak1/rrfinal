def find(connection, name):
    query = 'SELECT * FROM users WHERE name = ?'
    return connection.execute(query, (name,))
