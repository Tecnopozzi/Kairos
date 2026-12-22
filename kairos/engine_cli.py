"""Start the OpenAI-compatible endpoint on its own, without the assistant bootstrap."""
import sys


def main() -> None:
    from kairos import config
    if config.USO != 'modello':
        sys.exit('kairos-engine: set KAIROS_USO=modello (or leave it unset)')
    if not config.OPENAI_API_KEY_INBOUND:
        sys.exit('kairos-engine: set KAIROS_OPENAI_API_KEY to the key clients must send as Bearer token')
    from kairos.extensions.channels.openai_api import OpenAIChannel
    OpenAIChannel().start(None)


if __name__ == '__main__':
    main()
