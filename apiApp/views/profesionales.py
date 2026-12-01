from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from administracionApp.forms import ProfesionalForm, UsuarioSeguridadForm
from administracionApp.models import Profesional
from administracionApp.views import generar_clave_segura, registrar_auditoria
from usuariosApp.correo import enviar_credenciales
from usuariosApp.models import ClaveTemporal, asignar_rol

from ..autenticacion import ERROR
from ..excepciones import validar_formulario
from ..permissions import ROLES, es_administrador, permiso_por_roles, roles_de
from ..serializers.profesionales import ProfesionalCompletoSerializer, ProfesionalEscrituraSerializer, ProfesionalPublicoSerializer

PermisoProfesionales = permiso_por_roles(lectura=ROLES, escritura=('Administrador',))


class PaginacionProfesionales(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'tamano'
    max_page_size = 100


EJEMPLO_COMPLETO = {
    'id_profesional': 8, 'rut': '12.345.678-5', 'nombres': 'Carla', 'apellido_paterno': 'Muñoz',
    'apellido_materno': 'Díaz', 'telefono': '+56912345678', 'correo': 'cmunoz@laserena.cl', 'id_cargo': 2,
    'cargo': 'Gestor Territorial', 'id_delegacion': 3, 'delegacion': 'Delegación Centro', 'rol': 'Profesional', 'estado': True,
}
EJEMPLO_PUBLICO = {c: v for c, v in EJEMPLO_COMPLETO.items() if c not in ('rut', 'telefono', 'correo', 'rol')}
EJEMPLO_ENTRADA = {
    'rut': '12345678-5', 'nombres': 'Carla', 'apellido_paterno': 'Muñoz', 'apellido_materno': 'Díaz',
    'telefono': '+56912345678', 'correo': 'cmunoz@laserena.cl', 'rol': 'Profesional', 'id_cargo': 2, 'id_delegacion': 3,
}
EJEMPLOS_LECTURA = [
    OpenApiExample('Administrador (todos los campos)', value=EJEMPLO_COMPLETO, response_only=True, status_codes=['200']),
    OpenApiExample('Otros perfiles (sin datos sensibles)', value=EJEMPLO_PUBLICO, response_only=True, status_codes=['200']),
]
EJEMPLOS_LISTA = [
    OpenApiExample('Administrador (todos los campos)', response_only=True, status_codes=['200'],
                   value={'count': 1, 'next': None, 'previous': None, 'results': [EJEMPLO_COMPLETO]}),
    OpenApiExample('Otros perfiles (sin datos sensibles)', response_only=True, status_codes=['200'],
                   value={'count': 1, 'next': None, 'previous': None, 'results': [EJEMPLO_PUBLICO]}),
]
EJEMPLO_ERROR_VALIDACION = OpenApiExample(
    'Datos inválidos', response_only=True, status_codes=['400'],
    value={'error': True, 'codigo': 400, 'mensaje': 'La solicitud tiene datos inválidos.',
           'detalle': {'rut': ['El RUT no es válido (dígito verificador incorrecto).']}},
)
CREDENCIALES_ENVIADAS = 'Profesional guardado. Sus credenciales se enviaron a su correo.'
CREDENCIALES_PENDIENTES = 'Profesional guardado, pero no se pudo enviar el correo. Use Reenviar credenciales en el sistema web.'
PAGINA = inline_serializer('PaginaProfesionales', {
    'count': serializers.IntegerField(),
    'next': serializers.URLField(allow_null=True),
    'previous': serializers.URLField(allow_null=True),
    'results': ProfesionalCompletoSerializer(many=True),
})
NO_AUTENTICADO = OpenApiResponse(ERROR, description='Sin token o con un token vencido.')
SIN_PERMISO = OpenApiResponse(ERROR, description='El perfil del usuario no puede realizar esta acción.')
NO_EXISTE = OpenApiResponse(ERROR, description='No existe un profesional con ese id o no pertenece a su delegación.')


def serializer_de_lectura(request):
    return ProfesionalCompletoSerializer if es_administrador(request.user) else ProfesionalPublicoSerializer


def profesionales_visibles(usuario):
    """Administrador y Coordinador ven a todos; Delegado y Profesional, solo a los de su delegación."""
    profesionales = (
        Profesional.objects.select_related('id_cargo', 'id_delegacion', 'usuario').prefetch_related('usuario__groups')
        .order_by('apellido_paterno', 'nombres', 'id_profesional')
    )
    if roles_de(usuario) & {'Administrador', 'Coordinador'}:
        return profesionales
    propio = getattr(usuario, 'profesional', None)
    return profesionales.filter(id_delegacion=propio.id_delegacion_id) if propio else profesionales.none()


def validar_entrada(request, profesional=None):
    """Valida los datos enviados y devuelve los formularios de la web: el de la cuenta y el del profesional."""
    entrada = ProfesionalEscrituraSerializer(profesional, data=request.data)
    entrada.is_valid(raise_exception=True)
    datos = entrada.validated_data
    cuenta = UsuarioSeguridadForm(
        {'email': datos['correo'], 'rol': datos['rol'].pk}, instance=profesional.usuario if profesional else None)
    validar_formulario(cuenta, {'email': 'correo'})
    ficha = ProfesionalForm(
        {**datos, 'id_cargo': datos['id_cargo'].pk, 'id_delegacion': datos['id_delegacion'].pk}, instance=profesional)
    validar_formulario(ficha)
    return cuenta.cleaned_data, ficha


def crear_cuenta(correo):
    clave = generar_clave_segura(10)
    usuario = User.objects.create_user(username=correo, email=correo, password=clave)
    ClaveTemporal.objects.update_or_create(usuario=usuario)
    return usuario, clave


def enviar_clave(request, profesional, clave):
    enlace = request.build_absolute_uri(reverse('usuariosApp:login'))
    return bool(enviar_credenciales(profesional.correo, profesional.nombres, clave, enlace))


@extend_schema(
    methods=['GET'], tags=['Profesionales'], summary='Listar profesionales', operation_id='profesionales_listar',
    description=(
        'Lista paginada de profesionales (25 por página). Administrador y Coordinador consultan todos; Delegado y Profesional, '
        'los de su delegación. Solo el Administrador recibe RUT, correo, teléfono y rol.'
    ),
    parameters=[
        OpenApiParameter('q', OpenApiTypes.STR, description='Busca por nombres o apellido paterno. El Administrador también puede buscar por RUT o correo.'),
        OpenApiParameter('estado', OpenApiTypes.STR, enum=['activos', 'inactivos', 'todos'],
                         description='Filtra por estado. Por defecto, activos.'),
        OpenApiParameter('page', OpenApiTypes.INT, description='Número de página.'),
        OpenApiParameter('tamano', OpenApiTypes.INT, description='Registros por página (máximo 100).'),
    ],
    responses={200: PAGINA, 400: OpenApiResponse(ERROR, description='Parámetro estado inválido.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: OpenApiResponse(ERROR, description='La página no existe.')},
    examples=EJEMPLOS_LISTA,
)
@extend_schema(
    methods=['POST'], tags=['Profesionales'], summary='Registrar un profesional', operation_id='profesionales_registrar',
    description=(
        'Registra un profesional activo y crea su cuenta con el rol indicado. Solo Administrador. La clave temporal se envía '
        'al correo del profesional y nunca se incluye en la respuesta; deberá cambiarla en su primer ingreso.'
    ),
    request=ProfesionalEscrituraSerializer,
    responses={
        201: inline_serializer('ProfesionalRegistrado', {
            'mensaje': serializers.CharField(), 'credenciales_enviadas': serializers.BooleanField(),
            'profesional': ProfesionalCompletoSerializer()}),
        400: OpenApiResponse(ERROR, description='Datos inválidos o repetidos.'),
        401: NO_AUTENTICADO, 403: SIN_PERMISO,
    },
    examples=[OpenApiExample('Nuevo profesional', value=EJEMPLO_ENTRADA, request_only=True),
              OpenApiExample('Profesional registrado', response_only=True, status_codes=['201'],
                             value={'mensaje': CREDENCIALES_ENVIADAS, 'credenciales_enviadas': True, 'profesional': EJEMPLO_COMPLETO}),
              EJEMPLO_ERROR_VALIDACION],
)
@api_view(['GET', 'POST'])
@permission_classes([PermisoProfesionales])
def profesionales_lista(request):
    if request.method == 'GET':
        profesionales = profesionales_visibles(request.user)
        estado = (request.query_params.get('estado') or 'activos').lower()
        if estado == 'activos':
            profesionales = profesionales.filter(estado=True)
        elif estado == 'inactivos':
            profesionales = profesionales.filter(estado=False)
        elif estado != 'todos':
            return Response({'error': True, 'codigo': 400, 'mensaje': 'El parámetro estado debe ser activos, inactivos o todos.'},
                            status=status.HTTP_400_BAD_REQUEST)
        consulta = (request.query_params.get('q') or '').strip()
        if consulta:
            filtro = Q(nombres__icontains=consulta) | Q(apellido_paterno__icontains=consulta)
            if es_administrador(request.user):
                filtro |= Q(rut__icontains=consulta) | Q(correo__icontains=consulta)
            profesionales = profesionales.filter(filtro)
        paginador = PaginacionProfesionales()
        pagina = paginador.paginate_queryset(profesionales, request)
        return paginador.get_paginated_response(serializer_de_lectura(request)(pagina, many=True).data)

    cuenta, ficha = validar_entrada(request)
    with transaction.atomic():
        usuario, clave = crear_cuenta(cuenta['email'])
        asignar_rol(usuario, cuenta['rol'])
        profesional = ficha.save(commit=False)
        profesional.usuario = usuario
        profesional.correo = cuenta['email']
        profesional.estado = True
        profesional.save()
        registrar_auditoria(request, 'CREACION', 'Profesional', profesional)
    enviadas = enviar_clave(request, profesional, clave)
    ubicacion = reverse('api:profesional_detalle', args=[profesional.pk])
    return Response(
        {'mensaje': CREDENCIALES_ENVIADAS if enviadas else CREDENCIALES_PENDIENTES, 'credenciales_enviadas': enviadas,
         'profesional': ProfesionalCompletoSerializer(profesional).data},
        status=status.HTTP_201_CREATED, headers={'Location': ubicacion},
    )


@extend_schema(
    methods=['GET'], tags=['Profesionales'], summary='Consultar un profesional', operation_id='profesionales_consultar',
    description='Detalle de un profesional. Solo el Administrador recibe RUT, correo, teléfono y rol.',
    responses={200: ProfesionalCompletoSerializer, 401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=EJEMPLOS_LECTURA,
)
@extend_schema(
    methods=['PUT'], tags=['Profesionales'], summary='Modificar un profesional', operation_id='profesionales_modificar',
    description=(
        'Reemplaza los datos y el rol del profesional; si cambia el correo, cambia también su nombre de usuario. '
        'Solo Administrador. El cambio queda en la auditoría.'
    ),
    request=ProfesionalEscrituraSerializer,
    responses={200: ProfesionalCompletoSerializer, 400: OpenApiResponse(ERROR, description='Datos inválidos o repetidos.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=[OpenApiExample('Datos actualizados', value=EJEMPLO_ENTRADA, request_only=True),
              OpenApiExample('Profesional modificado', value=EJEMPLO_COMPLETO, response_only=True, status_codes=['200']),
              EJEMPLO_ERROR_VALIDACION],
)
@extend_schema(
    methods=['DELETE'], tags=['Profesionales'], summary='Desactivar un profesional', operation_id='profesionales_desactivar',
    description=(
        'Borrado lógico: el profesional queda inactivo, su cuenta se bloquea y se conserva su historial. '
        'Solo Administrador, que no puede desactivarse a sí mismo.'
    ),
    responses={
        200: inline_serializer('ProfesionalDesactivado', {'mensaje': serializers.CharField(), 'profesional': ProfesionalCompletoSerializer()}),
        400: OpenApiResponse(ERROR, description='Intento de desactivar la propia cuenta.'),
        401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE,
    },
    examples=[OpenApiExample('Profesional desactivado', response_only=True, status_codes=['200'],
                             value={'mensaje': 'Profesional desactivado y sin acceso al sistema. Su historial se conserva.',
                                    'profesional': {**EJEMPLO_COMPLETO, 'estado': False}})],
)
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([PermisoProfesionales])
def profesional_detalle(request, pk):
    profesional = get_object_or_404(profesionales_visibles(request.user), pk=pk)

    if request.method == 'GET':
        return Response(serializer_de_lectura(request)(profesional).data)

    anterior = model_to_dict(profesional)
    if request.method == 'PUT':
        cuenta, ficha = validar_entrada(request, profesional)
        usuario, clave = profesional.usuario, None
        with transaction.atomic():
            if usuario is None:
                usuario, clave = crear_cuenta(cuenta['email'])
            else:
                usuario.username = usuario.email = cuenta['email']
                usuario.save()
            asignar_rol(usuario, cuenta['rol'])
            profesional = ficha.save(commit=False)
            profesional.usuario = usuario
            profesional.correo = cuenta['email']
            profesional.save()
            registrar_auditoria(request, 'EDICION', 'Profesional', profesional, anterior)
        if clave:
            enviar_clave(request, profesional, clave)
        return Response(ProfesionalCompletoSerializer(Profesional.objects.get(pk=pk)).data)

    if profesional.usuario_id == request.user.pk:
        raise ValidationError({'detail': 'No puede desactivar su propia cuenta.'})
    if not profesional.estado:
        return Response({'mensaje': 'El profesional ya estaba desactivado.',
                         'profesional': ProfesionalCompletoSerializer(profesional).data})
    with transaction.atomic():
        profesional.estado = False
        profesional.save(update_fields=['estado'])
        registrar_auditoria(request, 'CAMBIO_ESTADO', 'Profesional', profesional, anterior)
        if profesional.usuario:
            profesional.usuario.is_active = False
            profesional.usuario.save(update_fields=['is_active'])
    return Response({'mensaje': 'Profesional desactivado y sin acceso al sistema. Su historial se conserva.',
                     'profesional': ProfesionalCompletoSerializer(profesional).data})


rutas = [
    path('profesionales/', profesionales_lista, name='profesionales_lista'),
    path('profesionales/<int:pk>/', profesional_detalle, name='profesional_detalle'),
]
