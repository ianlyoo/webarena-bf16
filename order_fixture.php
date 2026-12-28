<?php
// Run only inside a disposable administrator instance. No configuration is printed.
declare(strict_types=1);
chdir('/var/www/magento2');
$op = getenv('TRIAL_OPERATION');
if (!in_array($op, ['inspect', 'cancel', 'ship', 'clear', 'retain', 'match'], true)) {
    throw new Exception('Unknown operation');
}
if (in_array($op, ['cancel', 'ship'], true)) {
    require 'app/bootstrap.php';
    $manager = Magento\Framework\App\Bootstrap::create(BP, $_SERVER)->getObjectManager();
    $manager->get(Magento\Framework\App\State::class)->setAreaCode('adminhtml');
    if ($op === 'cancel') {
        if (!$manager->get(Magento\Sales\Api\OrderManagementInterface::class)->cancel(302)) {
            throw new Exception('Unable to cancel order');
        }
    } else {
        $track = $manager->create(Magento\Sales\Api\Data\ShipmentTrackCreationInterface::class);
        $track->setTrackNumber('24353446464');
        $track->setCarrierCode('dhl');
        $track->setTitle('DHL');
        $manager->get(Magento\Sales\Api\ShipOrderInterface::class)
            ->execute(307, [], false, false, null, [$track]);
    }
    echo "OK\n";
    exit;
}
$c = (require 'app/etc/env.php')['db']['connection']['default'];
$db = new PDO('mysql:host='.$c['host'].';dbname='.$c['dbname'], $c['username'], $c['password']);
$db->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
$db->beginTransaction();
$q = $db->query("SELECT bookmark_id, config FROM ui_bookmark
    WHERE namespace='sales_order_grid' AND identifier='current'");
$views = $q->fetchAll(PDO::FETCH_ASSOC);
if (count($views) !== 1) throw new Exception('Expected exactly one current grid');
$view = $views[0];
$config = json_decode($view['config'], false, 512, JSON_THROW_ON_ERROR);
$filters = $config->current->filters;
if (in_array($op, ['retain', 'clear', 'match'], true)) {
    $filters->applied = (object) ['placeholder'=>true];
    if ($op !== 'clear') $filters->applied->increment_id = $op === 'retain' ? '302' : '307';
    $stmt = $db->prepare('UPDATE ui_bookmark SET config=? WHERE bookmark_id=?');
    $stmt->execute([json_encode($config, JSON_THROW_ON_ERROR), $view['bookmark_id']]);
    $db->commit();
    echo "OK\n";
    exit;
}
$report = ['filter' => clone $filters->applied];
unset($filters->applied->increment_id);
$report['other_view_sha256'] = hash('sha256', json_encode($config, JSON_THROW_ON_ERROR));
$byOrder = [];
$tables = [
    'sales_order'=>'entity_id', 'sales_order_address'=>'parent_id',
    'sales_order_item'=>'order_id', 'sales_order_payment'=>'parent_id',
    'sales_order_status_history'=>'parent_id', 'sales_order_tax'=>'order_id',
    'sales_invoice'=>'order_id', 'sales_shipment'=>'order_id',
    'sales_shipment_track'=>'order_id', 'sales_creditmemo'=>'order_id'
];
foreach ($tables as $table=>$key) {
    $rows = $db->query("SELECT * FROM $table");
    while ($row=$rows->fetch(PDO::FETCH_ASSOC)) {
        $id = $row[$key];
        if (!$id) continue;
        $byOrder[$id][] = hash('sha256', $table.serialize($row));
        if ($table==='sales_order' && in_array($id, [299,302,307])) {
            $report['status'][$id]=$row['status'];
        }
        if ($table==='sales_shipment_track' && $row['track_number']==='24353446464'
            && $row['title']==='DHL') $report['tracking'][]=(int)$id;
        if ($table==='sales_order_address' && trim($row['street'])==='456 Oak Avenue'
            && $row['city']==='New York' && $row['postcode']==='10001'
            && in_array($row['region'], ['NY','New York'])) $report['address'][]=(int)$id;
    }
}
foreach ($byOrder as $id=>$hashes) {
    sort($hashes);
    $report['orders'][$id] = hash('sha256', implode('', $hashes));
}
$db->commit();
echo json_encode($report, JSON_THROW_ON_ERROR), "\n";
