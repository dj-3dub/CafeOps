# One provider block serves both targets. With use_localstack = true (the default)
# every endpoint points at LocalStack and the dummy credentials are used; with
# false, the endpoints and credentials are null and the provider falls back to
# real AWS and the normal credential chain.
locals {
  localstack_endpoint = var.use_localstack ? var.localstack_endpoint : null
}

provider "aws" {
  region = var.aws_region

  access_key                  = var.use_localstack ? "test" : null
  secret_key                  = var.use_localstack ? "test" : null
  skip_credentials_validation = var.use_localstack
  skip_requesting_account_id  = var.use_localstack
  skip_region_validation      = var.use_localstack

  endpoints {
    apigateway = local.localstack_endpoint
    dynamodb   = local.localstack_endpoint
    iam        = local.localstack_endpoint
    lambda     = local.localstack_endpoint
    logs       = local.localstack_endpoint
    sts        = local.localstack_endpoint
  }

  default_tags {
    tags = {
      Project     = "CafeOps"
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}
