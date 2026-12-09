import argparse
import sys


def prepare(src):
    sys.path.insert(0, src)
    import shrinkflation

    for module_name in ("pyspark.cloudpickle", "cloudpickle"):
        try:
            module = __import__(module_name, fromlist=["register_pickle_by_value"])
            module.register_pickle_by_value(shrinkflation)
        except Exception:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--src", required=True)
    known, rest = parser.parse_known_args()
    prepare(known.src)

    from shrinkflation.pipeline.run import main

    main(rest)
