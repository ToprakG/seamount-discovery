.PHONY: test live

test:
	PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v

live:
	./server/run.sh
