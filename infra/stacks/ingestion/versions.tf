terraform {
  required_version = ">= 1.8"

  # Partial configuration: the CLI passes bucket, key (refinery/<stage>/ingestion.tfstate),
  # region and use_lockfile=true at init.
  backend "s3" {}

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.73"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      project = "refinery"
      stage   = var.stage
      stack   = "ingestion"
    }
  }
}

data "aws_caller_identity" "current" {}
