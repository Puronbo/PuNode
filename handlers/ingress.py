class IngressHandler:
    async def handle(self, packet):
        if not packet.raw_content:
            packet.is_valid = False
            packet.reason = "Empty packet"
