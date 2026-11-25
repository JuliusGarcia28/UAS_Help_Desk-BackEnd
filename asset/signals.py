from django.db.models.signals import pre_save
from django.dispatch import receiver

from .models import Asset
from .utils import create_asset_snapshot

# Campos que generan un registro en el historial al cambiar
FIELDS_TO_TRACK = (
    "hostname", "asset_type", "model", "serial_number",
    "operative_system", "cpu", "ram", "ip_address",
    "status", "responsible_id",
)


@receiver(pre_save, sender=Asset)
def save_asset_history(sender, instance, **kwargs):

    # Registro nuevo → no guardar histórico
    if instance._state.adding:
        return

    # Una sola consulta: trae el estado anterior junto con
    # el responsable y su departamento para el snapshot.
    old_asset = (
        Asset.objects
        .select_related("responsible__department")
        .filter(pk=instance.pk)
        .first()
    )

    if old_asset is None:
        return

    changed = any(
        getattr(old_asset, field) != getattr(instance, field)
        for field in FIELDS_TO_TRACK
    )

    if changed:
        create_asset_snapshot(old_asset, reason="update")
