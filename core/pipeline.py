class IngressPipeline:
    def __init__(self):
        self.handlers = []

    def add_handler(self, handler):
        self.handlers.append(handler)

    async def run(self, packet):
        for handler in self.handlers:
            await handler.handle(packet)
            if not packet.is_valid:
                break
