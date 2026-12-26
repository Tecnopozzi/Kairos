"""Start the OpenAI-compatible endpoint on its own, without the assistant bootstrap."""
import argparse
import sys


def main() -> None:
    parser = argparse.ArgumentParser(prog='kairos-engine', description=__doc__)
    parser.add_argument('--serve-model', action='append', default=[], metavar='ID',
                        help='also serve this cloud model id, e.g. openrouter:vendor/model '
                             '(repeatable or comma-separated; adds to KAIROS_SERVE_MODELS)')
    args = parser.parse_args()
    from kairos import config
    if config.USO != 'modello':
        sys.exit('kairos-engine: set KAIROS_USO=modello (or leave it unset)')
    from kairos.extensions.channels.openai_api import OpenAIChannel, check_inbound_key, check_served_models
    problem = check_inbound_key(config.OPENAI_API_KEY_INBOUND)
    if problem:
        sys.exit(f'kairos-engine: {problem}')
    # Empty pieces stay in, so `--serve-model ''` is refused rather than ignored.
    config.OPENAI_SERVE_MODELS = tuple(dict.fromkeys((*config.OPENAI_SERVE_MODELS, *(
        m.strip() for value in args.serve_model for m in value.split(',')))))
    try:
        check_served_models(config.OPENAI_SERVE_MODELS)
    except ValueError as exc:
        sys.exit(f'kairos-engine: {exc}')
    OpenAIChannel().start(None)


if __name__ == '__main__':
    main()
