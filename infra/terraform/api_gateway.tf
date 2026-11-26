# REST API with one top-level resource per function (/items, /orders, /stock),
# each with a {proxy+} child. Both use Lambda proxy integration; the function
# does its own routing. OPTIONS preflights are answered by API Gateway (MOCK)
# so they never cost a Lambda invocation.

resource "aws_api_gateway_rest_api" "api" {
  name        = "cafeops-api"
  description = "CafeOps inventory and ordering API"

  endpoint_configuration {
    types = ["REGIONAL"]
  }
}

resource "aws_api_gateway_resource" "root" {
  for_each = local.functions

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_rest_api.api.root_resource_id
  path_part   = each.key
}

resource "aws_api_gateway_resource" "proxy" {
  for_each = local.functions

  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_resource.root[each.key].id
  path_part   = "{proxy+}"
}

locals {
  # Six routes: "items", "items_proxy", "orders", ...
  routes = merge(
    { for fn in keys(local.functions) : fn => { fn = fn, resource_id = aws_api_gateway_resource.root[fn].id, proxy = false } },
    { for fn in keys(local.functions) : "${fn}_proxy" => { fn = fn, resource_id = aws_api_gateway_resource.proxy[fn].id, proxy = true } },
  )
}

resource "aws_api_gateway_method" "any" {
  for_each = local.routes

  rest_api_id        = aws_api_gateway_rest_api.api.id
  resource_id        = each.value.resource_id
  http_method        = "ANY"
  authorization      = "NONE"
  request_parameters = each.value.proxy ? { "method.request.path.proxy" = true } : {}
}

resource "aws_api_gateway_integration" "lambda" {
  for_each = local.routes

  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = each.value.resource_id
  http_method             = aws_api_gateway_method.any[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.fn[each.value.fn].invoke_arn
}

resource "aws_lambda_permission" "apigw" {
  for_each = local.functions

  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn[each.key].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.api.execution_arn}/*/*/${each.key}*"
}

# ---------------- CORS preflight ----------------

resource "aws_api_gateway_method" "options" {
  for_each = local.routes

  rest_api_id   = aws_api_gateway_rest_api.api.id
  resource_id   = each.value.resource_id
  http_method   = "OPTIONS"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "options" {
  for_each = local.routes

  rest_api_id       = aws_api_gateway_rest_api.api.id
  resource_id       = each.value.resource_id
  http_method       = aws_api_gateway_method.options[each.key].http_method
  type              = "MOCK"
  request_templates = { "application/json" = "{\"statusCode\": 200}" }
}

resource "aws_api_gateway_method_response" "options" {
  for_each = local.routes

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = each.value.resource_id
  http_method = aws_api_gateway_method.options[each.key].http_method
  status_code = "200"

  response_parameters = {
    "method.response.header.Access-Control-Allow-Origin"  = true
    "method.response.header.Access-Control-Allow-Headers" = true
    "method.response.header.Access-Control-Allow-Methods" = true
  }
}

resource "aws_api_gateway_integration_response" "options" {
  for_each = local.routes

  rest_api_id = aws_api_gateway_rest_api.api.id
  resource_id = each.value.resource_id
  http_method = aws_api_gateway_method.options[each.key].http_method
  status_code = aws_api_gateway_method_response.options[each.key].status_code

  response_parameters = {
    "method.response.header.Access-Control-Allow-Origin"  = "'${var.cors_allow_origin}'"
    "method.response.header.Access-Control-Allow-Headers" = "'Content-Type,Authorization'"
    "method.response.header.Access-Control-Allow-Methods" = "'GET,POST,PUT,PATCH,DELETE,OPTIONS'"
  }

  depends_on = [aws_api_gateway_integration.options]
}

# ---------------- Deployment ----------------

resource "aws_api_gateway_deployment" "api" {
  rest_api_id = aws_api_gateway_rest_api.api.id

  # API Gateway only serves what has been deployed. Redeploy whenever any route,
  # method or integration changes; without this, edits silently never go live.
  triggers = {
    # Hash only the fields that define routing; whole-resource hashes include
    # computed attributes that change on refresh and force needless redeploys.
    redeployment = sha1(jsonencode([
      [for r in merge(aws_api_gateway_resource.root, aws_api_gateway_resource.proxy) : [r.id, r.path_part]],
      [for m in merge(aws_api_gateway_method.any, aws_api_gateway_method.options) : [m.id, m.authorization]],
      [for i in aws_api_gateway_integration.lambda : [i.id, i.type, i.uri]],
      [for i in aws_api_gateway_integration.options : [i.id, i.type]],
      [for r in aws_api_gateway_integration_response.options : [r.id, r.response_parameters]],
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "api" {
  rest_api_id   = aws_api_gateway_rest_api.api.id
  deployment_id = aws_api_gateway_deployment.api.id
  stage_name    = var.environment
}

resource "aws_api_gateway_method_settings" "all" {
  rest_api_id = aws_api_gateway_rest_api.api.id
  stage_name  = aws_api_gateway_stage.api.stage_name
  method_path = "*/*"

  settings {
    throttling_rate_limit  = var.throttle_rate_limit
    throttling_burst_limit = var.throttle_burst_limit
  }
}
