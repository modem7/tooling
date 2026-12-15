#!/bin/sh
docker run --rm -v "$PWD:/work:ro" -e HOME=/tmp registry.example.test/team/app:1.4.0 --help
