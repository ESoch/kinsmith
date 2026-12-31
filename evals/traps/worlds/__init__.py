"""The ten cases, in the order they are numbered. Each gives (question, answer, archive files)."""

from . import (
    amberlode,
    brindlecombe,
    gorsewillow,
    jessamund,
    larkspur,
    mallowfield,
    nettlebury,
    odgerby,
    pellowby,
    wrenfold,
)

ALL = {
    "01-silent-index": gorsewillow.world,
    "02-misread-name": jessamund.world,
    "03-locked-page": brindlecombe.world,
    "04-drifting-numbers": pellowby.world,
    "05-form-without-box": odgerby.world,
    "06-torn-page": wrenfold.world,
    "07-near-miss": amberlode.world,
    "08-one-name-twice": larkspur.world,
    "09-one-witness": mallowfield.world,
    "10-wrong-year": nettlebury.world,
}
