#!/usr/bin/env python3
import random
import hashlib

class EAN13Generator:
    PREFIX = '2026'  # Собственный префикс HouseTeka

    @staticmethod
    def calculate_checksum(code_12: str) -> str:
        odd_sum = sum(int(code_12[i]) for i in range(0, 12, 2))
        even_sum = sum(int(code_12[i]) for i in range(1, 12, 2))
        total = odd_sum * 3 + even_sum
        return str((10 - (total % 10)) % 10)

    @staticmethod
    def generate_random() -> str:
        random_part = ''.join(str(random.randint(0, 9)) for _ in range(8))
        code_12 = EAN13Generator.PREFIX + random_part
        return code_12 + EAN13Generator.calculate_checksum(code_12)

    @staticmethod
    def generate_from_article(article: str, supplier_id: int) -> str:
        if not article:
            return EAN13Generator.generate_random()
        hash_bytes = hashlib.md5(f'{article}_{supplier_id}'.encode()).digest()
        numeric_str = ''.join(str(b % 10) for b in hash_bytes[:8])
        code_12 = EAN13Generator.PREFIX + numeric_str
        return code_12 + EAN13Generator.calculate_checksum(code_12)

    @staticmethod
    def validate(ean13: str) -> bool:
        if len(ean13) != 13 or not ean13.isdigit():
            return False
        return ean13[12] == EAN13Generator.calculate_checksum(ean13[:12])
