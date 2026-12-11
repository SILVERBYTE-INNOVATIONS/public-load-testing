import os
import random
import psycopg

DATABASE_URL = os.environ["DATABASE_URL"]
ROWS = 50_000

ADJECTIVES = ["Compact", "Wireless", "Pro", "Ultra", "Eco", "Smart", "Rugged", "Slim"]
NOUNS = ["Speaker", "Keyboard", "Monitor", "Charger", "Mouse", "Hub", "Camera", "Drive"]
CATEGORIES = ["audio", "input", "display", "power", "storage", "video"]


def main():
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS products")
            cur.execute(
                """
                CREATE TABLE products (
                    id SERIAL PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    price NUMERIC(10,2) NOT NULL
                )
                """
            )
            rows = [
                (
                    f"{random.choice(ADJECTIVES)} {random.choice(NOUNS)} {i}",
                    random.choice(CATEGORIES),
                    round(random.uniform(5, 500), 2),
                )
                for i in range(ROWS)
            ]
            with cur.copy(
                "COPY products (name, category, price) FROM STDIN"
            ) as copy:
                for r in rows:
                    copy.write_row(r)
        conn.commit()
    print(f"Seeded {ROWS} products.")


if __name__ == "__main__":
    main()