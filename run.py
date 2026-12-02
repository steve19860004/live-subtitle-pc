from app import net

net.setup()

from app.main import main  # noqa: E402

if __name__ == "__main__":
    main()
