output "api_endpoint" {
  description = "Base URL of the CafeOps API."
  value = (
    var.use_localstack
    ? "${var.localstack_endpoint}/_aws/execute-api/${aws_api_gateway_rest_api.api.id}/${aws_api_gateway_stage.api.stage_name}"
    : aws_api_gateway_stage.api.invoke_url
  )
}

output "lambda_functions" {
  description = "Deployed Lambda function names."
  value       = { for k, fn in aws_lambda_function.fn : k => fn.function_name }
}

output "dynamodb_tables" {
  description = "DynamoDB table names."
  value       = local.tables
}
