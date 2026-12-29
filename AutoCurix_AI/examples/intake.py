"""Example application source for static inspection."""


class SupportRequest:
    def __init__(self, reference):
        self.reference = reference


def make_ticket(reference):
    return SupportRequest(reference)
