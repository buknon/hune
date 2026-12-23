output "function" {
  description = "Start a run by hand: aws lambda invoke --function-name <this> /dev/stdout"
  value       = aws_lambda_function.run.function_name
}

output "bucket" {
  description = "Where everything is kept."
  value       = aws_s3_bucket.data.bucket
}

output "data" {
  description = "HUNE_DATA_DIR of the function. Use it on a laptop to read the same data."
  value       = "s3://${aws_s3_bucket.data.bucket}/${var.subject}"
}

output "github_connection" {
  description = "Authorise this connection in the console before setting checks_enabled."
  value       = aws_codeconnections_connection.github.arn
}
