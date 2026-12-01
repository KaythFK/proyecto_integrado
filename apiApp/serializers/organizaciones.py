from rest_framework import serializers

from administracionApp.models import Delegacion
from comunidadApp.models import OrganizacionComunitaria
from config.utils import (
    validar_organizacion_matriz,
    validar_rango_fechas_organizacion,
)


def _limpiar_texto_obligatorio(valor, campo):
    texto = ' '.join((valor or '').split())
    if not texto:
        raise serializers.ValidationError(f'El campo {campo} no puede quedar vacío.')
    return texto


class OrganizacionComunitariaSerializer(serializers.ModelSerializer):
    """Representación de una organización comunitaria para respuestas de lectura."""

    delegacion_nombre = serializers.CharField(
        source='id_delegacion.nombre',
        read_only=True,
        allow_null=True,
        help_text='Nombre de la delegación municipal asociada.',
    )
    organizacion_matriz_nombre = serializers.CharField(
        source='organizacion_matriz.nombre',
        read_only=True,
        allow_null=True,
        help_text='Nombre de la Junta de Vecinos matriz, si aplica.',
    )

    class Meta:
        model = OrganizacionComunitaria
        fields = [
            'id_organizacion',
            'nombre',
            'tipo',
            'subtipo',
            'direccion',
            'territorio',
            'socios_activos',
            'fecha_formacion',
            'fecha_inscripcion_reg_date',
            'n_reg_pj',
            'n_reg_dir',
            'id_delegacion',
            'delegacion_nombre',
            'organizacion_matriz',
            'organizacion_matriz_nombre',
            'estado',
        ]
        read_only_fields = fields


class OrganizacionComunitariaEscrituraSerializer(serializers.ModelSerializer):
    """Datos aceptados al crear o modificar una organización comunitaria. El estado se gestiona con DELETE."""

    nombre = serializers.CharField(
        max_length=150,
        help_text='Nombre oficial de la organización comunitaria.',
    )
    tipo = serializers.ChoiceField(
        choices=OrganizacionComunitaria.TipoOrganizacion.choices,
        default=OrganizacionComunitaria.TipoOrganizacion.TERRITORIAL,
        help_text='Tipo de organización: TERRITORIAL o FUNCIONAL.',
    )
    subtipo = serializers.ChoiceField(
        choices=OrganizacionComunitaria.SubtipoOrganizacion.choices,
        default=OrganizacionComunitaria.SubtipoOrganizacion.JUNTA_VECINOS,
        help_text='Subtipo de organización comunitaria.',
    )
    direccion = serializers.CharField(
        max_length=200,
        help_text='Dirección o domicilio de la organización.',
    )
    territorio = serializers.CharField(
        max_length=45,
        help_text='Territorio o unidad vecinal asociada.',
    )
    socios_activos = serializers.IntegerField(
        required=False,
        default=0,
        min_value=0,
        help_text='Cantidad de socios activos (no puede ser negativa).',
    )
    fecha_formacion = serializers.DateField(
        required=False,
        allow_null=True,
        help_text='Fecha de formación (YYYY-MM-DD). No puede ser futura.',
    )
    fecha_inscripcion_reg_date = serializers.DateField(
        required=False,
        allow_null=True,
        help_text='Fecha de inscripción en el registro (YYYY-MM-DD). No puede ser futura ni anterior a fecha_formacion.',
    )
    n_reg_pj = serializers.CharField(
        max_length=50,
        help_text='Número de registro de personalidad jurídica.',
    )
    n_reg_dir = serializers.CharField(
        max_length=50,
        help_text='Número de registro de directorio.',
    )
    id_delegacion = serializers.PrimaryKeyRelatedField(
        queryset=Delegacion.objects.all(),
        required=False,
        allow_null=True,
        help_text='ID de la delegación municipal.',
    )
    organizacion_matriz = serializers.PrimaryKeyRelatedField(
        queryset=OrganizacionComunitaria.objects.all(),
        required=False,
        allow_null=True,
        help_text='ID de organización matriz (debe ser una Junta de Vecinos activa y distinta de sí misma).',
    )

    class Meta:
        model = OrganizacionComunitaria
        fields = [
            'nombre',
            'tipo',
            'subtipo',
            'direccion',
            'territorio',
            'socios_activos',
            'fecha_formacion',
            'fecha_inscripcion_reg_date',
            'n_reg_pj',
            'n_reg_dir',
            'id_delegacion',
            'organizacion_matriz',
        ]

    def validate_nombre(self, valor):
        return _limpiar_texto_obligatorio(valor, 'nombre')

    def validate_direccion(self, valor):
        return _limpiar_texto_obligatorio(valor, 'dirección')

    def validate_territorio(self, valor):
        return _limpiar_texto_obligatorio(valor, 'territorio')

    def validate_n_reg_pj(self, valor):
        return _limpiar_texto_obligatorio(valor, 'n_reg_pj')

    def validate_n_reg_dir(self, valor):
        return _limpiar_texto_obligatorio(valor, 'n_reg_dir')

    def validate(self, attrs):
        instancia = self.instance

        fecha_formacion = attrs.get(
            'fecha_formacion',
            instancia.fecha_formacion if instancia else None,
        )
        fecha_inscripcion = attrs.get(
            'fecha_inscripcion_reg_date',
            instancia.fecha_inscripcion_reg_date if instancia else None,
        )
        errores_fechas = validar_rango_fechas_organizacion(fecha_formacion, fecha_inscripcion)
        if errores_fechas:
            raise serializers.ValidationError(errores_fechas)

        matriz = attrs.get(
            'organizacion_matriz',
            instancia.organizacion_matriz if instancia else None,
        )
        if matriz is not None:
            try:
                validar_organizacion_matriz(instancia, matriz)
            except Exception as exc:
                mensaje = exc.messages if hasattr(exc, 'messages') else str(exc)
                raise serializers.ValidationError({'organizacion_matriz': mensaje})

        delegacion = attrs.get(
            'id_delegacion',
            instancia.id_delegacion if instancia else None,
        )
        if delegacion is not None and not delegacion.estado:
            raise serializers.ValidationError({'id_delegacion': 'La delegación seleccionada está inactiva.'})

        return attrs