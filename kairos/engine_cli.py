"""Avvio nativo del solo endpoint, senza bootstrap dell'assistente."""

def main() -> None:
    from kairos.extensions.channels.openai_api import OpenAIChannel
    OpenAIChannel().start(None)


if __name__ == '__main__':
    main()
