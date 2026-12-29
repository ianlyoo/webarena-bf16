<?php
// Read only. Return matches for the task's literal value, never customer data.
declare(strict_types=1);
chdir('/var/www/magento2');
$c = (require 'app/etc/env.php')['db']['connection']['default'];
$db = new PDO('mysql:host='.$c['host'].';dbname='.$c['dbname'], $c['username'], $c['password']);
$db->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
$db->exec('START TRANSACTION READ ONLY');
$query = "SELECT entity_id, address_type, TRIM(street)='456 Oak Avenue' AS street_match,
    city='New York' AS city_match, postcode='10001' AS zip_match,
    region IN ('NY','New York') AS region_match
    FROM sales_order_address WHERE parent_id=299 ORDER BY entity_id";
$rows=[];
foreach($db->query($query) as $r){
    $rows[]=['id'=>(int)$r['entity_id'], 'kind'=>$r['address_type'],
        'street'=>(bool)$r['street_match'], 'city'=>(bool)$r['city_match'],
        'zip'=>(bool)$r['zip_match'], 'state'=>(bool)$r['region_match']];
}
$db->rollBack();
echo json_encode(['at'=>gmdate('c'),'order'=>299,'rows'=>$rows], JSON_THROW_ON_ERROR),"\n";
