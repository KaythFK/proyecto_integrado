from datetime import date

from rest_framework import serializers

from administracionApp.models import Vecino
from comunidadApp.models import AfiliacionVecino, OrganizacionComunitaria

from ..permissions import es_administrador
from .vecinos import enmascarar_rut


def _limpiar_texto_obligatorio(valor, campo):
    texto = ' '.join((valor or '').split())
    if not texto:
        raise serializers.ValidationError(f'El campo {campo} no puede quedar vacío.')
    return texto


class AfiliacionVecinoSerializer(serializers.ModelSerializer):
    """Representación de una afiliación de vecino para respuestas de lectura."""

    vecino_nombre = serializers.SerializerMethodField(
        help_text='Nombre completo del vecino afiliado.',
    )
    vecino_rut = serializers.SerializerMethodField(
        help_text='RUT del vecino (enmascarado para perfiles distintos de Administrador).',
    )
    organizacion_nombre = serializers.CharField(
        source='organizacion.nombre',
        read_only=True,
        help_text='Nombre de la organización comunitaria.',
    )
    organizacion_tipo = serializers.CharField(
        source='organizacion.tipo',
        read_only=True,
        help_text='Tipo de organización (TERRITORIAL o FUNCIONAL).',
    )

    class Meta:
        model = AfiliacionVecino
        fields = [
            'id_afiliacion',
            'vecino',
            'vecino_rut',
            'vecino_nombre',
            'organizacion',
            'organizacion_nombre',
            'organizacion_tipo',
            'cargo_organizacion',
            'fecha_ingreso',
            'estado',
        ]
        read_only_fields = fields

    def get_vecino_nombre(self, obj) -> str:
        if not obj.vecino:
            return ''
        partes = [obj.vecino.nombres, obj.vecino.apellido_paterno, obj.vecino.apellido_materno or '']
        return ' '.join(p.strip() for p in partes if p and p.strip())

    def get_vecino_rut(self, obj) -> str:
        if not obj.vecino:
            return ''
        request = self.context.get('request')
        if request and es_administrador(request.user):
            return obj.vecino.rut
        return enmascarar_rut(obj.vecino.rut) or ''


class AfiliacionVecinoEscrituraSerializer(serializers.ModelSerializer):
    """Datos aceptados al registrar o modificar una afiliación de vecino."""

    vecino = serializers.PrimaryKeyRelatedField(
        queryset=Vecino.objects.all(),
        help_text='ID del vecino a afiliar.',
    )
    organizacion = serializers.PrimaryKeyRelatedField(
        queryset=OrganizacionComunitaria.objects.all(),
        help_text='ID de la organización comunitaria.',
    )
    cargo_organizacion = serializers.CharField(
        max_length=100,
        help_text='Cargo o rol dentro de la organización (por ejemplo: Socio, Presidente, Tesorero).',
    )
    fecha_ingreso = serializers.DateField(
        required=False,
        allow_null=True,
        help_text='Fecha de ingreso a la organización (YYYY-MM-DD). No puede ser futura.',
    )

    class Meta:
        model = AfiliacionVecino
        fields = [
            'vecino',
            'organizacion',
            'cargo_organizacion',
            'fecha_ingreso',
        ]

    def validate_cargo_organizacion(self, valor):
        return _limpiar_texto_obligatorio(valor, 'cargo_organizacion')

    def validate_fecha_ingreso(self, valor):
        if valor and valor > date.today():
            raise serializers.ValidationError('La fecha de ingreso no puede ser en el futuro.')
        return valor

    def validate(self, attrs):
        instancia = self.instance
        vecino = attrs.get('vecino', instancia.vecino if instancia else None)
        organizacion = attrs.get('organizacion', instancia.organizacion if instancia else None)

        if vecino is not None and not vecino.estado:
            raise serializers.ValidationError({'vecino': 'No se puede afiliar a un vecino inactivo.'})

        if organizacion is not None and not organizacion.estado:
            raise serializers.ValidationError({
                'organizacion': 'No se puede afiliar a una organización comunitaria inactiva.'
            })

        # Verifica que no exista otra afiliación activa para el mismo vecino y organización
        if vecino is not None and organizacion is not None:
            duplicadas = AfiliacionVecino.objects.filter(
                vecino=vecino,
                organizacion=organizacion,
                estado=True,
            )
            if instancia is not None:
                duplicadas = duplicadas.exclude(pk=instancia.pk)
            if duplicadas.exists():
                raise serializers.ValidationError(
                    'El vecino ya cuenta con una afiliación activa en esta organización comunitaria.'
                )

        return attrs