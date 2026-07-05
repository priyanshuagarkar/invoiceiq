###############################################################################
# Step Functions — Invoice Approval State Machine
#
# Pattern: wait-for-task-token
#   1. WaitForCallback: sends SQS "approval_resume" message with task token,
#      then blocks until SendTaskSuccess / SendTaskFailure is called.
#   2. ResumeProcessing: sends SQS "approval_callback" to trigger graph resume.
#   3. HandleTimeout: fires on 72-hour HeartbeatTimeout — marks invoice EXPIRED.
###############################################################################

resource "aws_sfn_state_machine" "invoice_approval" {
  name     = "${var.project}-approval-${var.environment}"
  role_arn = var.sfn_role_arn

  definition = jsonencode({
    Comment = "Invoice AP approval workflow — wait-for-task-token"
    StartAt = "WaitForCallback"
    States = {
      WaitForCallback = {
        Type     = "Task"
        Resource = "arn:aws:states:::sqs:sendMessage.waitForTaskToken"
        Parameters = {
          QueueUrl.$     = "$.queue_url"
          MessageBody = {
            message_type = "approval_resume"
            "task_token.$"  = "$$.Task.Token"
            "invoice_id.$"  = "$.invoice_id"
            "tenant_id.$"   = "$.tenant_id"
            "approval_id.$" = "$.approval_id"
          }
        }
        HeartbeatSeconds = 3600    # 1-hour heartbeat
        TimeoutSeconds   = 259200  # 72 hours
        ResultPath       = "$.approval_result"
        Catch = [
          {
            ErrorEquals = ["States.HeartbeatTimeout", "States.Timeout"]
            Next        = "HandleTimeout"
            ResultPath  = "$.error"
          }
        ]
        Next = "ResumeProcessing"
      }

      ResumeProcessing = {
        Type     = "Task"
        Resource = "arn:aws:states:::sqs:sendMessage"
        Parameters = {
          QueueUrl.$   = "$.queue_url"
          MessageBody = {
            message_type         = "approval_callback"
            "invoice_id.$"       = "$.invoice_id"
            "tenant_id.$"        = "$.tenant_id"
            "approval_id.$"      = "$.approval_id"
            "action.$"           = "$.approval_result.action"
            "action_by.$"        = "$.approval_result.action_by"
            "action_at.$"        = "$.approval_result.action_at"
          }
        }
        End = true
      }

      HandleTimeout = {
        Type     = "Task"
        Resource = "arn:aws:states:::sqs:sendMessage"
        Parameters = {
          QueueUrl.$   = "$.queue_url"
          MessageBody = {
            message_type         = "approval_callback"
            "invoice_id.$"       = "$.invoice_id"
            "tenant_id.$"        = "$.tenant_id"
            "approval_id.$"      = "$.approval_id"
            action               = "expired"
            action_by            = "system"
            "action_at.$"        = "$$.State.EnteredTime"
          }
        }
        End = true
      }
    }
  })

  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.sfn.arn}:*"
    include_execution_data = false
    level                  = "ERROR"
  }

  tracing_configuration {
    enabled = true
  }

  tags = var.tags
}

resource "aws_cloudwatch_log_group" "sfn" {
  name              = "/aws/states/${var.project}-approval-${var.environment}"
  retention_in_days = 30
  tags              = var.tags
}
