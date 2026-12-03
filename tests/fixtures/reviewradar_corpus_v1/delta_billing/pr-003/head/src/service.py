CLIENT = ExternalClient()

class Service:
    def run(self):
        return CLIENT.fetch()
