class BusinessError(Exception):
    pass

class ActividadNoEncontradaError(BusinessError):
    pass

class EstudianteNoEncontradoError(BusinessError):
    pass

class EncuestaNoRequeridaError(BusinessError):
    pass

class EncuestaPendienteError(BusinessError):
    pass
class AsistenciaError(BusinessError):
    pass

class CreditosError(BusinessError):
    pass

class AuthError(Exception):
    pass

class UsuarioNoEncontradoError(AuthError):
    pass