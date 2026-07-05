output "state_machine_arn" {
  description = "ARN of the invoice approval state machine"
  value       = aws_sfn_state_machine.invoice_approval.arn
}

output "state_machine_name" {
  description = "Name of the invoice approval state machine"
  value       = aws_sfn_state_machine.invoice_approval.name
}
