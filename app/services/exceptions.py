class BusinessError(Exception):
    pass

class EncuestaNoRequeridaError(BusinessError):
    pass

class EncuestaPendienteError(BusinessError):
    pass
class AsistenciaError(BusinessError):
    pass

class CreditosError(BusinessError):
    pass