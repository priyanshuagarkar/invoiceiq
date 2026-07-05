output "api_task_role_arn" {
  value = aws_iam_role.api_task.arn
}

output "api_task_role_name" {
  value = aws_iam_role.api_task.name
}

output "worker_task_role_arn" {
  value = aws_iam_role.worker_task.arn
}

output "worker_task_role_name" {
  value = aws_iam_role.worker_task.name
}

output "api_execution_role_arn" {
  value = aws_iam_role.ecs_execution.arn
}

output "worker_execution_role_arn" {
  value = aws_iam_role.ecs_execution.arn
}
