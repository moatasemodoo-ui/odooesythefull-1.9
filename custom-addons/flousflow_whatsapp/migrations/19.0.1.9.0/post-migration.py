# Systray unread badge (19.0.1.9.0): backfill conversation.unread_count
# for conversations that predate the field. The counter's steady-state
# definition is "inbound customer messages the team has not opened
# yet"; for history, the closest faithful reconstruction is "inbound
# messages that arrived after the team's last outbound reply" (or all
# inbound messages when the team never replied) — the same set the
# follow-up SLA treats as waiting. Message ids are monotonic with
# creation, so the comparison runs on ids, immune to same-second
# timestamps. Terminal conversations (closed / spam / blocked) are
# never listed by the systray and keep the field's default of zero.


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE flousflow_whatsapp_conversation AS conversation
           SET unread_count = counts.unread
          FROM (
                SELECT message.conversation_id AS conversation_id,
                       COUNT(*) AS unread
                  FROM flousflow_whatsapp_message AS message
                 WHERE message.direction = 'inbound'
                   AND message.id > COALESCE((
                        SELECT MAX(outbound.id)
                          FROM flousflow_whatsapp_message AS outbound
                         WHERE outbound.conversation_id = message.conversation_id
                           AND outbound.direction = 'outbound'
                   ), 0)
                 GROUP BY message.conversation_id
               ) AS counts
         WHERE conversation.id = counts.conversation_id
           AND conversation.state NOT IN ('closed', 'spam', 'blocked')
        """
    )
