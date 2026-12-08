"""One error shape for both dialects: plain language first, technical detail second, always a next step."""
class MercuryError(Exception):
    def __init__(self, message, hint=None, code="M100", detail=None):
        super().__init__(message)
        self.message, self.hint, self.code, self.detail = message, hint, code, detail
    def render(self):
        s = self.message
        if self.hint: s += f"\n  Try: {self.hint}"
        if self.detail: s += f"\n  Details [{self.code}]: {self.detail}"
        return s
class NotFound(MercuryError):
    def __init__(self, m, hint=None): super().__init__(m, hint, "M204")
class Ambiguous(MercuryError):
    """More than one thing matches. Mercury asks instead of guessing."""
    def __init__(self, m, options): super().__init__(m, None, "M300"); self.options = list(options)
    def render(self): return self.message + "\n" + "\n".join(f"  {i+1}. {o}" for i, o in enumerate(self.options))
class NeedsPrivilege(MercuryError):
    def __init__(self, m, hint): super().__init__(m, hint, "M403")
class Cancelled(MercuryError):
    def __init__(self, m="Cancelled. Nothing was changed."): super().__init__(m, None, "M499")
class CommandFailed(MercuryError):
    def __init__(self, m, detail=None): super().__init__(m, None, "M500", detail)
