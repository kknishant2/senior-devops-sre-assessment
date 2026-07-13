.PHONY: up down test lint build helm terraform

up:
	docker compose up --build

down:
	docker compose down -v

test:
	python -m pytest -q

lint:
	ruff check app tests

build:
	docker build -t account-service:local .

helm:
	helm lint helm/account-service
	helm template account-service helm/account-service

terraform:
	terraform -chdir=terraform fmt -check
	terraform -chdir=terraform init -backend=false
	terraform -chdir=terraform validate
