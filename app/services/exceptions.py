class BusinessError(Exception):
    pass

class EncuestaNoRequeridaError(BusinessError):
    pass

class AsistenciaError(BusinessError):
    pass

class CreditosError(BusinessError):
    pass