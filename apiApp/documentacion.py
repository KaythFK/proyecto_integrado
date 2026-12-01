COMUNES = {
    '429': 'Demasiadas solicitudes en un minuto.',
    '500': 'Error interno del servidor, sin detalle técnico.',
}


def agregar_respuestas_comunes(result, generator, request, public):
    """Documenta en todas las operaciones los errores que cualquier endpoint puede devolver."""
    for operaciones in result['paths'].values():
        for operacion in operaciones.values():
            for codigo, descripcion in COMUNES.items():
                operacion['responses'].setdefault(codigo, {
                    'description': descripcion,
                    'content': {'application/json': {'schema': {'$ref': '#/components/schemas/Error'}}},
                })
    return result
