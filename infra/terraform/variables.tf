variable "allowed_account_ids" {
  description = "AWS accounts Terraform may deploy to. The default is AWS Emulator's fixed account; set your own account ID to deploy to AWS."
  type        = list(string)
  default     = ["000000000000"]
}

variable "aws_region" {
  description = "AWS region to deploy into."
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment name, used for the API stage and resource tags."
  type        = string
  default     = "dev"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,15}$", var.environment))
    error_message = "environment must be 2-16 lowercase letters, digits or hyphens."
  }
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for the Lambda log groups."
  type        = number
  default     = 14
}

variable "log_level" {
  description = "Python log level for the Lambda functions."
  type        = string
  default     = "INFO"
}

variable "cors_allow_origin" {
  description = "Value of Access-Control-Allow-Origin. Restrict this to the UI's origin outside local development."
  type        = string
  default     = "*"
}

variable "throttle_rate_limit" {
  description = "Steady-state requests per second allowed across the API stage."
  type        = number
  default     = 50
}

variable "throttle_burst_limit" {
  description = "Maximum burst of concurrent requests allowed across the API stage."
  type        = number
  default     = 100
}
