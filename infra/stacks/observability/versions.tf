terraform {
  required_version = ">= 1.8"

  # Partial configuration: the CLI passes bucket, key (refinery/<stage>/observability.tfstate),
  # region and use_lockfile=true at init.
  backend "s3" {}

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      project = "refinery"
      stage   = var.stage
      stack   = "observability"
    }
  }
}

data "aws_caller_identity" "current" {}
