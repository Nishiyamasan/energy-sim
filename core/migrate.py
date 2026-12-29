from .database import migrate

if __name__ == "__main__":
    migrate()
    print("Storage lab schema is ready.")
