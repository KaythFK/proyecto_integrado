from rest_framework import serializers

from administracionApp.models import Delegacion, Profesional


class DelegacionSerializer(serializers.ModelSerializer):
    responsable_nombre = serializers.SerializerMethodField(help_text='Nombre del profesional responsable.')

    class Meta:
        model = Delegacion
        fields = ['id_delegacion', 'nombre', 'territorio', 'calle', 'numero_calle', 'responsable', 'responsable_nombre', 'estado']

    def get_responsable_nombre(self, delegacion) -> str | None:
        return str(delegacion.responsable) if delegacion.responsable else None


class DelegacionEscrituraSerializer(serializers.ModelSerializer):
    """Datos que se aceptan al registrar o modificar una delegación. El estado solo cambia con DELETE."""

    nombre = serializers.CharField(min_length=4, max_length=55, help_text='Nombre de la delegación; no puede repetirse.')
    territorio = serializers.CharField(max_length=45)
    calle = serializers.CharField(max_length=60, required=False, allow_blank=True, allow_null=True)
    numero_calle = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=2147483647)
    responsable = serializers.PrimaryKeyRelatedField(
        queryset=Profesional.objects.all(), required=False, allow_null=True, help_text='Id del profesional responsable.')

    class Meta:
        model = Delegacion
        fields = ['nombre', 'territorio', 'calle', 'numero_calle', 'responsable']
