"""Reference core for the global seamount discovery pipeline."""

from .gravity import (
    G,
    EOTVOS,
    cone_volume,
    fit_profile,
    gaussian_volume,
    height_uncertainty,
    invert_height,
    mass,
    phi,
    sediment_corrected_height,
    vgg_peak,
    vgg_profile,
)
from .models import Candidate, Discovery, Inversion, Novelty
from .score import ScoreWeights, confidence

__all__ = [
    "G",
    "EOTVOS",
    "phi",
    "vgg_peak",
    "vgg_profile",
    "invert_height",
    "gaussian_volume",
    "cone_volume",
    "mass",
    "fit_profile",
    "sediment_corrected_height",
    "height_uncertainty",
    "Candidate",
    "Inversion",
    "Novelty",
    "Discovery",
    "ScoreWeights",
    "confidence",
]
