output "api_endpoint" {
  description = "Invoke URL of the API stage on AWS. On AWS Emulator, `make` builds the local URL from api_id and api_stage instead."
  value       = aws_api_gateway_stage.api.invoke_url
}

output "api_id" {
  description = "REST API ID."
  value       = aws_api_gateway_rest_api.api.id
}

output "api_stage" {
  description = "Name of the deployed API stage."
  value       = aws_api_gateway_stage.api.stage_name
}

output "lambda_functions" {
  description = "Deployed Lambda function names."
  value       = { for k, fn in aws_lambda_function.fn : k => fn.function_name }
}

output "dynamodb_tables" {
  description = "DynamoDB table names."
  value       = local.tables
}
