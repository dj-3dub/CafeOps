# Three tables, one per entity. See docs/decisions/0002-table-per-entity.md.

resource "aws_dynamodb_table" "items" {
  name         = "Items"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "sku"

  attribute {
    name = "sku"
    type = "S"
  }

  point_in_time_recovery {
    enabled = !var.use_localstack
  }
}

resource "aws_dynamodb_table" "orders" {
  name         = "Orders"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = !var.use_localstack
  }
}

# Append-only stock ledger. The GSI serves "movements for one SKU, newest first".
resource "aws_dynamodb_table" "movements" {
  name         = "StockMovements"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }

  attribute {
    name = "sku"
    type = "S"
  }

  attribute {
    name = "ts"
    type = "N"
  }

  global_secondary_index {
    name            = "sku-ts-index"
    hash_key        = "sku"
    range_key       = "ts"
    projection_type = "ALL"
  }

  point_in_time_recovery {
    enabled = !var.use_localstack
  }
}
