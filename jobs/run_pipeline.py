import argparse
import sys

if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--src", required=True)
    known, rest = parser.parse_known_args()
    sys.path.insert(0, known.src)

    import shrinkflation
    from pyspark import cloudpickle
    from shrinkflation.pipeline.run import main

    cloudpickle.register_pickle_by_value(shrinkflation)
    main(rest)
