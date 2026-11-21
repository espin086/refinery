# Glue Data Catalog: free for the first million objects, nothing running (ADR 0020).

resource "aws_glue_catalog_database" "main" {
  name        = local.database
  description = "Refinery ${var.stage}: label ledger, published dataset records, control snapshot."
}

# Every table reads gzip JSON lines. The ledger and dataset_records tables are partitioned and
# get their partitions from `refinery analytics sync`, which points each one at an exact
# prefix, so no other object in the zone is ever read. The remaining tables are the control
# snapshot the same command rewrites under analytics/control/ in the artifacts zone.
resource "aws_glue_catalog_table" "this" {
  for_each = local.tables

  database_name = aws_glue_catalog_database.main.name
  name          = each.key
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    classification = "json"
    EXTERNAL       = "TRUE"
  }

  dynamic "partition_keys" {
    for_each = each.value.partitions
    content {
      name = partition_keys.value[0]
      type = partition_keys.value[1]
    }
  }

  storage_descriptor {
    location      = "s3://${var.buckets[each.value.zone]}/${each.value.prefix}"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
      parameters = {
        "ignore.malformed.json" = "true"
      }
    }

    dynamic "columns" {
      for_each = each.value.columns
      content {
        name = columns.value[0]
        type = columns.value[1]
      }
    }
  }
}
