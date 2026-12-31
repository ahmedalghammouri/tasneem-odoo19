def migrate(cr, version):
    """T-314: leads that were answered before this version get the date of their first known response."""
    cr.execute("""
        WITH response AS (
            SELECT lead_id, MIN(moment) AS moment FROM (
                SELECT opportunity_id AS lead_id, create_date AS moment FROM sale_order WHERE opportunity_id IS NOT NULL
                UNION ALL
                SELECT lead_id, create_date FROM industry360_test_drive WHERE lead_id IS NOT NULL
                UNION ALL
                SELECT m.res_id, m.date
                  FROM mail_message m
                  JOIN ir_model_data d ON d.res_id = m.subtype_id AND d.model = 'mail.message.subtype'
                       AND d.module = 'mail' AND d.name = 'mt_comment'
                  JOIN res_users u ON u.partner_id = m.author_id AND u.share IS NOT TRUE
                 WHERE m.model = 'crm.lead' AND m.message_type IN ('comment', 'email_outgoing')
                   AND m.is_internal IS NOT TRUE
            ) known GROUP BY lead_id
        )
        UPDATE crm_lead l
           SET i360_first_response = GREATEST(r.moment, l.create_date),
               i360_response_hours = GREATEST(EXTRACT(EPOCH FROM r.moment - l.create_date) / 3600.0, 0)
          FROM response r
         WHERE r.lead_id = l.id AND l.i360_first_response IS NULL""")
