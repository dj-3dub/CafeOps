locals {
  tables = {
    ITEMS_TABLE  = aws_dynamodb_table.items.name
    ORDERS_TABLE = aws_dynamodb_table.orders.name
    MOVES_TABLE  = aws_dynamodb_table.movements.name
  }

  # Each function: the routes it owns and exactly the DynamoDB actions it needs.
  # iam.tf turns `permissions` into one least-privilege role per function.
  functions = {
    items = {
      description = "Menu catalogue: create, read, update and delete items"
      permissions = [
        { table = aws_dynamodb_table.items.arn, actions = ["dynamodb:Scan", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem"] },
        { table = aws_dynamodb_table.movements.arn, actions = ["dynamodb:PutItem"] },
      ]
    }
    orders = {
      description = "Atomic order placement and order status transitions"
      permissions = [
        { table = aws_dynamodb_table.items.arn, actions = ["dynamodb:BatchGetItem", "dynamodb:UpdateItem"] },
        { table = aws_dynamodb_table.orders.arn, actions = ["dynamodb:Scan", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"] },
        { table = aws_dynamodb_table.movements.arn, actions = ["dynamodb:PutItem"] },
      ]
    }
    stock = {
      description = "Stock in/out and the stock movement ledger"
      permissions = [
        { table = aws_dynamodb_table.items.arn, actions = ["dynamodb:GetItem", "dynamodb:UpdateItem"] },
        { table = aws_dynamodb_table.movements.arn, actions = ["dynamodb:PutItem"] },
        { table = "${aws_dynamodb_table.movements.arn}/index/sku-ts-index", actions = ["dynamodb:Query"] },
      ]
    }
  }

  src_dir = "${path.module}/../../src"
}

# One package per function: the shared `common` package plus its own handler.
data "archive_file" "lambda" {
  for_each = local.functions

  type        = "zip"
  source_dir  = local.src_dir
  output_path = "${path.module}/.build/${each.key}.zip"
  excludes = concat(
    [for name in keys(local.functions) : "handlers/${name}.py" if name != each.key],
    tolist(fileset(local.src_dir, "**/__pycache__/**")),
  )
}

resource "aws_cloudwatch_log_group" "lambda" {
  for_each = local.functions

  name              = "/aws/lambda/cafeops-${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "fn" {
  for_each = local.functions

  function_name    = "cafeops-${each.key}"
  description      = each.value.description
  role             = aws_iam_role.lambda[each.key].arn
  runtime          = "python3.12"
  handler          = "handlers.${each.key}.handler"
  filename         = data.archive_file.lambda[each.key].output_path
  source_code_hash = data.archive_file.lambda[each.key].output_base64sha256
  memory_size      = 256
  timeout          = 10

  environment {
    # Credentials and region are supplied by the Lambda runtime, on AWS and on
    # AWS Emulator alike. Setting AWS_* variables here is rejected by real AWS.
    variables = merge(local.tables, {
      LOG_LEVEL         = var.log_level
      CORS_ALLOW_ORIGIN = var.cors_allow_origin
    })
  }

  depends_on = [aws_cloudwatch_log_group.lambda, aws_iam_role_policy.lambda]
}
