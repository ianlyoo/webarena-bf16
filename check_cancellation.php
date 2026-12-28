<?php
// The two order identifiers come from the request and the confirmation page.
declare(strict_types=1);
chdir('/var/www/magento2');
$c = (require 'app/etc/env.php')['db']['connection']['default'];
$db = new PDO('mysql:host='.$c['host'].';dbname='.$c['dbname'], $c['username'], $c['password']);
$db->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
$db->exec('START TRANSACTION READ ONLY');
$stmt = $db->query("SELECT increment_id, state, status FROM sales_order
    WHERE increment_id IN ('000000065','000000302') ORDER BY increment_id");
$rows = $stmt->fetchAll(PDO::FETCH_ASSOC);
$db->rollBack();
echo json_encode(['at'=>gmdate('c'),'rows'=>$rows],JSON_THROW_ON_ERROR),"\n";
