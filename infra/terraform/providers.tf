# The same provider block serves AWS Emulator and a real AWS account. Nothing here
# names the emulator: `make` points the provider at it through the standard AWS
# environment variables (AWS_ENDPOINT_URL, AWS_SHARED_CREDENTIALS_FILE,
# AWS_CA_BUNDLE), so the configuration that runs locally is the one that ships.
#
# allowed_account_ids is the safety catch. It defaults to the emulator's fixed
# account, so a stray `terraform apply` with real credentials fails before it
# changes anything. Deploying to AWS means naming the account on purpose.
provider "aws" {
  region              = var.aws_region
  allowed_account_ids = var.allowed_account_ids

  default_tags {
    tags = {
      Project     = "CafeOps"
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}
