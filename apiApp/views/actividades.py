import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from actividadApp.forms import ActividadDelegadoForm, ActividadForm, ActividadProfesionalForm
from actividadApp.models import Actividad
from administracionApp.models import Profesional
from administracionApp.views import registrar_auditoria
from config.utils import actividad_aprobada, con_marca_aprobada, validar_cierre_semanal, validar_datos_vecino_actividad
from tuboApp.models import Compromiso

from ..autenticacion import ERROR
from ..excepciones import validar_formulario
from ..permissions import ROLES, permiso_por_roles, roles_de
from ..serializers.actividades import ActividadEscrituraSerializer, ActividadSerializer

ESCRITURA = ('Administrador', 'Delegado', 'Profesional')
PermisoActividades = permiso_por_roles(lectura=ROLES, escritura=ESCRITURA)


class PaginacionActividades(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'tamano'
    max_page_size = 100


EJEMPLO = {
    'id_actividad': 42, 'codigo_unico': 'ACT-2026-9F3A1C', 'fecha_registro': '2026-12-01T10:15:00-03:00',
    'fecha_finalizacion': '2026-12-01', 'fecha_comprometida': '2026-12-10',
    'solicitud_problema': 'Solicita reparación de luminaria en la plaza.', 'accion': 'Visita en terreno y derivación.',
    'es_coordinacion_preparatoria': False, 'estado_progreso': 'EN_PROCESO', 'en_tubo': True,
    'id_profesional': 8, 'profesional': 'Carla Muñoz', 'delegacion': 'Delegación Centro',
    'id_meta': 5, 'meta': 'Atenciones en terreno', 'periodo': 'Segundo semestre 2026',
    'id_organizacion': 4, 'organizacion': 'Junta de Vecinos Los Aromos',
    'solicitante_vecino': 15, 'vecino': 'María José Rojas', 'solicitante_profesional': None, 'aprobada': False,
    'compromisos': [{'id_compromiso': 7, 'territorio': 'Por asignar', 'fecha_comprometida': '2026-12-10',
                     'estado_progreso': 'INGRESADO', 'organizacion': 4, 'estado': True}],
    'estado': True,
}
EJEMPLO_ENTRADA = {
    'solicitud_problema': 'Solicita reparación de luminaria en la plaza.', 'accion': 'Visita en terreno y derivación.',
    'fecha_finalizacion': '2026-12-01', 'fecha_comprometida': '2026-12-10', 'es_coordinacion_preparatoria': False,
    'estado_progreso': 'EN_PROCESO', 'en_tubo': True, 'id_meta': 5, 'id_organizacion': 4, 'solicitante_vecino': 15,
}
ENTRADAS = [
    OpenApiExample('Profesional (registra a su nombre)', value=EJEMPLO_ENTRADA, request_only=True),
    OpenApiExample('Administrador o Delegado (indica el responsable)', request_only=True,
                   value={**EJEMPLO_ENTRADA, 'id_profesional': 8}),
]
EJEMPLOS_ERROR = [
    OpenApiExample('Tubo sin organización', response_only=True, status_codes=['400'],
                   value={'error': True, 'codigo': 400, 'mensaje': 'La solicitud tiene datos inválidos.',
                          'detalle': {'id_organizacion': ['Para generar un compromiso en el Tubo, selecciona la organización comunitaria.']}}),
    OpenApiExample('Tope diario', response_only=True, status_codes=['400'],
                   value={'error': True, 'codigo': 400, 'mensaje': 'La solicitud tiene datos inválidos.',
                          'detalle': {'no_field_errors': ['Superaste el tope máximo de 7 registros diarios.']}}),
]
PAGINA = inline_serializer('PaginaActividades', {
    'count': serializers.IntegerField(),
    'next': serializers.URLField(allow_null=True),
    'previous': serializers.URLField(allow_null=True),
    'results': ActividadSerializer(many=True),
})
NO_AUTENTICADO = OpenApiResponse(ERROR, description='Sin token o con un token vencido.')
SIN_PERMISO = OpenApiResponse(ERROR, description='El perfil del usuario no puede realizar esta acción.')
NO_EXISTE = OpenApiResponse(ERROR, description='No existe una actividad con ese id o está fuera de su alcance.')


def perfil_propio(usuario):
    profesional = getattr(usuario, 'profesional', None)
    if profesional is None:
        raise PermissionDenied('Su usuario no tiene un perfil de profesional asociado.')
    return profesional


def actividades_visibles(usuario):
    """Administrador y Coordinador ven todas; el Delegado, las de su delegación; el Profesional, las suyas."""
    actividades = con_marca_aprobada(Actividad.objects.all()).select_related(
        'id_profesional__id_delegacion', 'id_meta__id_cargo_item__id_item', 'id_meta__id_periodo',
        'id_organizacion', 'solicitante_vecino',
    ).prefetch_related('compromiso_set').order_by('-fecha_registro', '-id_actividad')
    roles = roles_de(usuario)
    if roles & {'Administrador', 'Coordinador'}:
        return actividades
    if 'Delegado' in roles:
        return actividades.filter(id_profesional__id_delegacion=perfil_propio(usuario).id_delegacion_id)
    return actividades.filter(id_profesional=perfil_propio(usuario))


def rol_de_escritura(usuario):
    roles = roles_de(usuario)
    return next(rol for rol in ESCRITURA if rol in roles)


def validar_modificable(usuario, actividad):
    rol = rol_de_escritura(usuario)
    if rol == 'Delegado' and actividad.id_profesional.id_delegacion_id != perfil_propio(usuario).id_delegacion_id:
        raise PermissionDenied('La actividad pertenece a otra delegación.')
    if rol == 'Profesional' and actividad.id_profesional_id != perfil_propio(usuario).pk:
        raise PermissionDenied('La actividad está asignada a otro profesional.')
    if actividad_aprobada(actividad):
        raise ValidationError({'detail': f'La actividad {actividad.codigo_unico} ya fue aprobada y no se puede modificar.'})


def validar_cambios_del_profesional(profesional, datos, anterior):
    """Al editar, el Profesional no puede saltarse las reglas que se le exigen al registrar."""
    errores = {}

    def revisar(campo, regla, valor):
        if valor and getattr(valor, 'pk', valor) != anterior[campo]:
            try:
                regla(valor)
            except DjangoValidationError as error:
                errores[campo] = error.messages

    revisar('solicitante_vecino', validar_datos_vecino_actividad, datos.get('solicitante_vecino'))
    revisar('fecha_finalizacion', validar_cierre_semanal, datos.get('fecha_finalizacion'))
    organizacion = datos.get('id_organizacion')
    if organizacion and organizacion.pk != anterior['id_organizacion'] and organizacion.id_delegacion_id != profesional.id_delegacion_id:
        errores['id_organizacion'] = ['La organización pertenece a otra delegación.']
    if errores:
        raise ValidationError(errores)


def validar_entrada(request, actividad=None):
    """Valida los datos enviados y devuelve el formulario de la web que corresponde al rol, listo para guardar."""
    entrada = ActividadEscrituraSerializer(actividad, data=request.data)
    entrada.is_valid(raise_exception=True)
    validados = entrada.validated_data
    rol = rol_de_escritura(request.user)

    datos = {campo: getattr(valor, 'pk', valor) for campo, valor in validados.items()}
    datos.setdefault('estado_progreso', actividad.estado_progreso if actividad else 'PENDIENTE')
    if rol == 'Profesional':
        propio = perfil_propio(request.user)
        if validados.get('id_profesional', propio) != propio:
            raise ValidationError({'id_profesional': ['El Profesional solo puede registrar actividades a su nombre.']})
        datos['id_profesional'] = propio.pk
        if actividad is None:
            formulario = ActividadProfesionalForm(datos, usuario_actual=request.user)
        else:
            validar_cambios_del_profesional(propio, validados, model_to_dict(actividad))
            formulario = ActividadForm(datos, instance=actividad)
    else:
        if actividad is not None:
            datos.setdefault('id_profesional', actividad.id_profesional_id)
        if rol == 'Delegado':
            formulario = ActividadDelegadoForm(datos, instance=actividad, delegacion=perfil_propio(request.user).id_delegacion)
        else:
            formulario = ActividadForm(datos, instance=actividad)
    validar_formulario(formulario)
    return formulario


def asegurar_compromiso(request, actividad):
    """Si la actividad pasa al Tubo y todavía no tiene compromiso, lo crea."""
    if not actividad.en_tubo or Compromiso.objects.filter(id_actividad=actividad).exists():
        return
    compromiso = Compromiso.objects.create(
        territorio='Por asignar',
        fecha_comprometida=actividad.fecha_comprometida or timezone.localdate() + timedelta(days=7),
        estado_progreso='INGRESADO',
        estado=True,
        id_funcionario=actividad.id_profesional,
        id_actividad=actividad,
        organizacion=actividad.id_organizacion,
    )
    registrar_auditoria(request, 'CREACION', 'Compromiso', compromiso)


def respuesta(actividad):
    return ActividadSerializer(Actividad.objects.get(pk=actividad.pk)).data


@extend_schema(
    methods=['GET'], tags=['Actividades'], summary='Listar actividades', operation_id='actividades_listar',
    description=(
        'Lista paginada de actividades (25 por página). Administrador y Coordinador consultan todas, el Delegado las de su '
        'delegación y el Profesional las suyas. Cada actividad incluye los compromisos que generó en el Tubo.'
    ),
    parameters=[
        OpenApiParameter('q', OpenApiTypes.STR, description='Busca por código o por la solicitud.'),
        OpenApiParameter('estado', OpenApiTypes.STR, enum=['activos', 'inactivos', 'todos'],
                         description='Filtra por estado. Por defecto, activos.'),
        OpenApiParameter('progreso', OpenApiTypes.STR, enum=['PENDIENTE', 'EN_PROCESO', 'FINALIZADA'],
                         description='Filtra por estado de progreso.'),
        OpenApiParameter('page', OpenApiTypes.INT, description='Número de página.'),
        OpenApiParameter('tamano', OpenApiTypes.INT, description='Registros por página (máximo 100).'),
    ],
    responses={200: PAGINA, 400: OpenApiResponse(ERROR, description='Parámetro estado o progreso inválido.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: OpenApiResponse(ERROR, description='La página no existe.')},
    examples=[OpenApiExample('Actividades', response_only=True, status_codes=['200'],
                             value={'count': 1, 'next': None, 'previous': None, 'results': [EJEMPLO]})],
)
@extend_schema(
    methods=['POST'], tags=['Actividades'], summary='Registrar una actividad', operation_id='actividades_registrar',
    description=(
        'Registra una actividad asociada a una meta y, si en_tubo es verdadero, crea en la misma operación su compromiso en el Tubo. '
        'El Profesional registra a su nombre, el Delegado para su equipo y el Administrador para cualquier profesional. '
        'Aplica las reglas del sistema web: la meta debe corresponder al cargo y a un período abierto, el paso al Tubo exige una '
        'organización y, para el Profesional, máximo 7 registros diarios, cierre semanal y vecino con nombre y teléfono.'
    ),
    request=ActividadEscrituraSerializer,
    responses={201: ActividadSerializer, 400: OpenApiResponse(ERROR, description='Datos inválidos o regla de negocio no cumplida.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO},
    examples=[*ENTRADAS, OpenApiExample('Actividad registrada', value=EJEMPLO, response_only=True, status_codes=['201']),
              *EJEMPLOS_ERROR],
)
@api_view(['GET', 'POST'])
@permission_classes([PermisoActividades])
def actividades_lista(request):
    if request.method == 'GET':
        actividades = actividades_visibles(request.user)
        estado = (request.query_params.get('estado') or 'activos').lower()
        if estado == 'activos':
            actividades = actividades.filter(estado=True)
        elif estado == 'inactivos':
            actividades = actividades.filter(estado=False)
        elif estado != 'todos':
            return Response({'error': True, 'codigo': 400, 'mensaje': 'El parámetro estado debe ser activos, inactivos o todos.'},
                            status=status.HTTP_400_BAD_REQUEST)
        progreso = (request.query_params.get('progreso') or '').upper()
        if progreso:
            if progreso not in dict(Actividad.OPCIONES_ESTADO_PROGRESO):
                return Response({'error': True, 'codigo': 400,
                                 'mensaje': 'El parámetro progreso debe ser PENDIENTE, EN_PROCESO o FINALIZADA.'},
                                status=status.HTTP_400_BAD_REQUEST)
            actividades = actividades.filter(estado_progreso=progreso)
        consulta = (request.query_params.get('q') or '').strip()
        if consulta:
            actividades = actividades.filter(Q(codigo_unico__icontains=consulta) | Q(solicitud_problema__icontains=consulta))
        paginador = PaginacionActividades()
        pagina = paginador.paginate_queryset(actividades, request)
        return paginador.get_paginated_response(ActividadSerializer(pagina, many=True).data)

    with transaction.atomic():
        if rol_de_escritura(request.user) == 'Profesional':
            # Dos solicitudes simultáneas del mismo profesional no deben superar el tope diario.
            Profesional.objects.select_for_update().get(pk=perfil_propio(request.user).pk)
        actividad = validar_entrada(request).save(commit=False)
        actividad.codigo_unico = f'ACT-{timezone.localdate().year}-{uuid.uuid4().hex[:6].upper()}'
        actividad.estado = True
        actividad.save()
        registrar_auditoria(request, 'CREACION', 'Actividad', actividad)
        asegurar_compromiso(request, actividad)
    ubicacion = reverse('api:actividad_detalle', args=[actividad.pk])
    return Response(respuesta(actividad), status=status.HTTP_201_CREATED, headers={'Location': ubicacion})


@extend_schema(
    methods=['GET'], tags=['Actividades'], summary='Consultar una actividad', operation_id='actividades_consultar',
    description='Detalle de una actividad dentro del alcance del usuario, con los compromisos que generó en el Tubo.',
    responses={200: ActividadSerializer, 401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=[OpenApiExample('Actividad', value=EJEMPLO, response_only=True, status_codes=['200'])],
)
@extend_schema(
    methods=['PUT'], tags=['Actividades'], summary='Modificar una actividad', operation_id='actividades_modificar',
    description=(
        'Reemplaza los datos de la actividad. No se permite si ya tiene una evidencia aprobada o si el período de la meta no está '
        'vigente. Si pasa al Tubo y no tiene compromiso, lo crea. El cambio queda en la auditoría.'
    ),
    request=ActividadEscrituraSerializer,
    responses={200: ActividadSerializer, 400: OpenApiResponse(ERROR, description='Datos inválidos o actividad ya aprobada.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=[*ENTRADAS, OpenApiExample('Actividad modificada', value=EJEMPLO, response_only=True, status_codes=['200']),
              *EJEMPLOS_ERROR[:1]],
)
@extend_schema(
    methods=['DELETE'], tags=['Actividades'], summary='Desactivar una actividad', operation_id='actividades_desactivar',
    description='Borrado lógico: la actividad queda inactiva y se conserva su historial. No se permite si ya tiene una evidencia aprobada.',
    responses={
        200: inline_serializer('ActividadDesactivada', {'mensaje': serializers.CharField(), 'actividad': ActividadSerializer()}),
        400: OpenApiResponse(ERROR, description='La actividad ya fue aprobada.'),
        401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE,
    },
    examples=[OpenApiExample('Actividad desactivada', response_only=True, status_codes=['200'],
                             value={'mensaje': 'Actividad desactivada. Su historial se conserva.',
                                    'actividad': {**EJEMPLO, 'estado': False}})],
)
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([PermisoActividades])
def actividad_detalle(request, pk):
    actividad = get_object_or_404(actividades_visibles(request.user), pk=pk)

    if request.method == 'GET':
        return Response(ActividadSerializer(actividad).data)

    validar_modificable(request.user, actividad)
    anterior = model_to_dict(actividad)
    if request.method == 'PUT':
        with transaction.atomic():
            actividad = validar_entrada(request, actividad).save()
            registrar_auditoria(request, 'EDICION', 'Actividad', actividad, anterior)
            asegurar_compromiso(request, actividad)
        return Response(respuesta(actividad))

    if not actividad.estado:
        return Response({'mensaje': 'La actividad ya estaba desactivada.', 'actividad': respuesta(actividad)})
    with transaction.atomic():
        actividad.estado = False
        actividad.save(update_fields=['estado'])
        registrar_auditoria(request, 'CAMBIO_ESTADO', 'Actividad', actividad, anterior)
    return Response({'mensaje': 'Actividad desactivada. Su historial se conserva.', 'actividad': respuesta(actividad)})


rutas = [
    path('actividades/', actividades_lista, name='actividades_lista'),
    path('actividades/<int:pk>/', actividad_detalle, name='actividad_detalle'),
]
