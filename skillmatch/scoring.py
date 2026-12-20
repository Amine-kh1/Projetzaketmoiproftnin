"""Calcul de couverture utilisé par le moteur et par la vérification du candidat."""


def calculate_coverage(requirements: list[dict]) -> dict:
    total = sum(item['weight'] for item in requirements)
    earned = sum(item['weight'] for item in requirements if item['status'] == 'matched')
    return {
        'score': (200 * earned + total) // (2 * total) if total else None,
        'earned_weight': earned,
        'total_weight': total,
    }
